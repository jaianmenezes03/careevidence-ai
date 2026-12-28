"""Offline object store tests: the shared contract plus S3 failure handling."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError, ReadTimeoutError
from pydantic import SecretStr

from careevidence.adapters.config import Settings
from careevidence.adapters.objects import (
    FilesystemObjectStore,
    S3ObjectStore,
    open_s3_object_store,
)
from careevidence.domain.errors import NotFoundError, UpstreamDataError, UpstreamUnavailableError
from tests.contract.object_store_contract import (
    CONTENT,
    Corrupt,
    ListableStore,
    ObjectStoreContract,
    make_version,
)

pytestmark = pytest.mark.contract


class FakeS3:
    """Behaves like the measured Garage v2.6.0: overwrites are accepted without complaint."""

    def __init__(self, page_size: int = 2) -> None:
        self.objects: dict[str, bytes] = {}
        self.puts = 0
        self._page_size = page_size

    def put_object(self, **kwargs: Any) -> dict[str, Any]:
        self.puts += 1
        self.objects[kwargs["Key"]] = kwargs["Body"]
        return {}

    def get_object(self, **kwargs: Any) -> dict[str, Any]:
        if kwargs["Key"] not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": io.BytesIO(self.objects[kwargs["Key"]])}

    def list_objects_v2(self, **kwargs: Any) -> dict[str, Any]:
        keys = sorted(k for k in self.objects if k.startswith(kwargs["Prefix"]))
        start = int(kwargs.get("ContinuationToken", 0))
        end = start + self._page_size
        return {
            "Contents": [{"Key": key} for key in keys[start:end]],
            "IsTruncated": end < len(keys),
            "NextContinuationToken": str(end),
        }


class TestFilesystemStore(ObjectStoreContract):
    @pytest.fixture
    def store(self, tmp_path: Path) -> ListableStore:
        return FilesystemObjectStore(tmp_path)

    @pytest.fixture
    def corrupt(self, tmp_path: Path) -> Corrupt:
        def write(key: str, content: bytes) -> None:
            (tmp_path / key).write_bytes(content)

        return write

    def test_no_partial_file_remains(self, store: ListableStore, tmp_path: Path) -> None:
        store.put(make_version(), CONTENT)
        assert not [path for path in tmp_path.rglob(".partial-*")]

    def test_missing_root_is_an_outage_not_an_empty_store(self, tmp_path: Path) -> None:
        store = FilesystemObjectStore(tmp_path / "missing")
        for call in (
            lambda: store.read(make_version()),
            lambda: store.put(make_version(), CONTENT),
            lambda: store.list_keys("tenant_alpha"),
        ):
            with pytest.raises(UpstreamUnavailableError):
                call()


class TestS3Store(ObjectStoreContract):
    @pytest.fixture
    def server(self) -> FakeS3:
        return FakeS3()

    @pytest.fixture
    def store(self, server: FakeS3) -> ListableStore:
        return S3ObjectStore(server, "bucket")

    @pytest.fixture
    def corrupt(self, server: FakeS3) -> Corrupt:
        return server.objects.__setitem__

    def test_listing_reads_every_page(self, store: ListableStore) -> None:
        versions = [make_version() for _ in range(5)]
        for version in versions:
            store.put(version, CONTENT)
        assert set(store.list_keys("tenant_alpha")) == {v.object_key for v in versions}

    def test_repeated_put_does_not_write_again(self, store: ListableStore, server: FakeS3) -> None:
        version = make_version()
        store.put(version, CONTENT)
        store.put(version, CONTENT)
        assert server.puts == 1

    def test_a_lost_write_is_reported(self) -> None:
        class Lossy(FakeS3):
            def put_object(self, **kwargs: Any) -> dict[str, Any]:
                return super().put_object(**{**kwargs, "Body": b"damaged"})

        with pytest.raises(UpstreamDataError):
            S3ObjectStore(Lossy(), "bucket").put(make_version(), CONTENT)

    def test_endless_listing_is_an_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("careevidence.adapters.objects.s3.MAX_LIST_PAGES", 2)
        server = FakeS3(page_size=1)
        store = S3ObjectStore(server, "bucket")
        for _ in range(3):
            store.put(make_version(), CONTENT)
        with pytest.raises(UpstreamDataError):
            store.list_keys("tenant_alpha")


@pytest.mark.parametrize(
    "error",
    [
        ClientError({"Error": {"Code": "NoSuchBucket"}}, "GetObject"),
        ClientError({"Error": {"Code": "AccessDenied"}}, "GetObject"),
        ClientError({}, "GetObject"),
        EndpointConnectionError(endpoint_url="http://secret-host"),
        ReadTimeoutError(endpoint_url="http://secret-host"),
        ConnectionResetError("secret-host"),
    ],
)
def test_outages_are_never_reported_as_missing(error: Exception) -> None:
    class Broken(FakeS3):
        def get_object(self, **kwargs: Any) -> dict[str, Any]:
            raise error

        def list_objects_v2(self, **kwargs: Any) -> dict[str, Any]:
            raise error

    store = S3ObjectStore(Broken(), "bucket")
    for call in (
        lambda: store.read(make_version()),
        lambda: store.put(make_version(), CONTENT),
        lambda: store.list_keys("tenant_alpha"),
    ):
        with pytest.raises(UpstreamUnavailableError) as caught:
            call()
        assert "secret" not in str(caught.value)
        assert caught.value.__cause__ is None
        assert not isinstance(caught.value, NotFoundError)


@pytest.mark.parametrize(
    ("key", "secret"), [(None, None), ("key", None), (None, SecretStr("s")), ("", SecretStr("s"))]
)
def test_missing_credentials_never_fall_back_to_the_environment(
    key: str | None, secret: SecretStr | None
) -> None:
    settings = Settings(object_store_access_key=key, object_store_secret_key=secret)
    with pytest.raises(UpstreamUnavailableError):
        open_s3_object_store(settings)
