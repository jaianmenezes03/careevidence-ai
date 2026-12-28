"""Object store over an S3-compatible server (Garage)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from careevidence.adapters.config import Settings
from careevidence.adapters.objects.integrity import require_declared_content, verified_content
from careevidence.domain.documents import DocumentVersion
from careevidence.domain.errors import NotFoundError, UpstreamDataError, UpstreamUnavailableError
from careevidence.domain.validation import require_domain_id

MAX_LIST_PAGES = 1000


class S3Client(Protocol):
    """The only S3 operations this adapter uses. There is no delete."""

    def put_object(self, **kwargs: Any) -> dict[str, Any]: ...

    def get_object(self, **kwargs: Any) -> dict[str, Any]: ...

    def list_objects_v2(self, **kwargs: Any) -> dict[str, Any]: ...


class S3ObjectStore:
    """Implements ``ObjectStorePort`` over one bucket."""

    def __init__(self, client: S3Client, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    def put(self, version: DocumentVersion, content: bytes) -> None:
        require_declared_content(version, content)
        try:
            self.read(version)
            return
        except NotFoundError:
            pass
        with _sanitized_errors():
            self._client.put_object(
                Bucket=self._bucket,
                Key=version.object_key,
                Body=content,
                ContentType=version.media_type,
            )
        self.read(version)

    def read(self, version: DocumentVersion) -> bytes:
        with _sanitized_errors():
            response = self._client.get_object(Bucket=self._bucket, Key=version.object_key)
            with response["Body"] as body:
                content: bytes = body.read(version.size_bytes + 1)
        return verified_content(version, content)

    def list_keys(self, tenant_id: str) -> tuple[str, ...]:
        """List stored keys of one tenant, to report objects that no version refers to."""
        require_domain_id(tenant_id)
        keys: list[str] = []
        arguments: dict[str, Any] = {"Bucket": self._bucket, "Prefix": f"{tenant_id}/"}
        for _ in range(MAX_LIST_PAGES):
            with _sanitized_errors():
                page = self._client.list_objects_v2(**arguments)
            keys.extend(item["Key"] for item in page.get("Contents", []))
            if not page.get("IsTruncated"):
                return tuple(sorted(keys))
            arguments["ContinuationToken"] = page["NextContinuationToken"]
        raise UpstreamDataError("The object listing is larger than the allowed limit.")


@contextmanager
def _sanitized_errors() -> Iterator[None]:
    """Translate SDK errors. Only a missing key means missing; a missing bucket does not."""
    try:
        yield
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "NoSuchKey":
            raise NotFoundError("Document content not found.") from None
        raise UpstreamUnavailableError("The object store is unavailable.") from None
    except (BotoCoreError, OSError):
        raise UpstreamUnavailableError("The object store is unavailable.") from None


def open_s3_object_store(settings: Settings) -> S3ObjectStore:
    """Build the store with bounded time and retries. Credentials come only from settings."""
    if not settings.object_store_access_key or settings.object_store_secret_key is None:
        raise UpstreamUnavailableError("Object store credentials are not configured.")
    client = boto3.client(
        "s3",
        endpoint_url=settings.object_store_endpoint,
        aws_access_key_id=settings.object_store_access_key,
        aws_secret_access_key=settings.object_store_secret_key.get_secret_value(),
        region_name="garage",
        config=Config(
            connect_timeout=3,
            read_timeout=15,
            retries={"total_max_attempts": 2},
            s3={"addressing_style": "path"},
            proxies={},
        ),
    )
    return S3ObjectStore(client, settings.object_store_bucket)
