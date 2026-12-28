"""Proof against a real Garage server. An unreachable server is a failure, never a skip.

Run it with ``uv run poe objects-up`` and ``uv run poe test-objects``.
"""

from __future__ import annotations

from typing import Any

import boto3
import pytest
from botocore.config import Config
from pydantic import SecretStr

from careevidence.adapters.config import Settings
from careevidence.adapters.objects import S3ObjectStore, open_s3_object_store
from careevidence.domain.errors import UpstreamUnavailableError
from tests.contract.object_store_contract import (
    CONTENT,
    Corrupt,
    ListableStore,
    ObjectStoreContract,
    make_version,
)

pytestmark = pytest.mark.integration

# Development values from compose.yaml, valid only for the local container.
ACCESS_KEY = "GK0000000000000000000000de"
SECRET_KEY = "de".rjust(64, "0")


def _settings(**changes: Any) -> Settings:
    values: dict[str, Any] = {
        "object_store_access_key": ACCESS_KEY,
        "object_store_secret_key": SecretStr(SECRET_KEY),
    }
    return Settings(**{**values, **changes})


@pytest.fixture(scope="module")
def raw_client() -> Any:
    """Direct access, to damage objects behind the adapter."""
    return boto3.client(
        "s3",
        endpoint_url=_settings().object_store_endpoint,
        aws_access_key_id=ACCESS_KEY,
        aws_secret_access_key=SECRET_KEY,
        region_name="garage",
        config=Config(s3={"addressing_style": "path"}),
    )


class TestLiveGarage(ObjectStoreContract):
    @pytest.fixture
    def store(self) -> ListableStore:
        return open_s3_object_store(_settings())

    @pytest.fixture
    def corrupt(self, raw_client: Any) -> Corrupt:
        def write(key: str, content: bytes) -> None:
            raw_client.put_object(Bucket=_settings().object_store_bucket, Key=key, Body=content)

        return write

    def test_server_still_ignores_conditional_writes(self, raw_client: Any) -> None:
        """Documents why the adapter checks hashes. If this fails, the server improved."""
        key, bucket = make_version().object_key, _settings().object_store_bucket
        raw_client.put_object(Bucket=bucket, Key=key, Body=b"one")
        raw_client.put_object(Bucket=bucket, Key=key, Body=b"two", IfNoneMatch="*")
        assert raw_client.get_object(Bucket=bucket, Key=key)["Body"].read() == b"two"


@pytest.mark.parametrize(
    "changes",
    [
        {"object_store_endpoint": "http://127.0.0.1:1"},
        {"object_store_bucket": "missing-bucket"},
        {"object_store_secret_key": SecretStr("wrong")},
    ],
)
def test_live_outages_and_bad_credentials_are_errors(changes: dict[str, Any]) -> None:
    store: S3ObjectStore = open_s3_object_store(_settings(**changes))
    with pytest.raises(UpstreamUnavailableError):
        store.read(make_version())
    with pytest.raises(UpstreamUnavailableError):
        store.put(make_version(), CONTENT)
