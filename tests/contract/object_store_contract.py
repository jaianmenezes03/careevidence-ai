"""Behavior every object store must have. Provide ``store`` and ``corrupt`` fixtures."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from typing import Protocol

import pytest

from careevidence.domain.documents import DocumentVersion
from careevidence.domain.errors import NotFoundError, UpstreamDataError, ValidationError
from careevidence.domain.ports import ObjectStorePort

CONTENT = b"%PDF-1.7 synthetic"


class ListableStore(ObjectStorePort, Protocol):
    def list_keys(self, tenant_id: str) -> tuple[str, ...]: ...


type Corrupt = Callable[[str, bytes], None]


def make_version(content: bytes = CONTENT, tenant_id: str = "tenant_alpha") -> DocumentVersion:
    """Use a fresh document ID, so a live server never carries state between tests."""
    return DocumentVersion(
        tenant_id=tenant_id,
        patient_id="patient_syn_01",
        document_id=f"doc_{uuid.uuid4().hex}",
        version_id="v1",
        content_sha256=hashlib.sha256(content).hexdigest(),
        media_type="application/pdf",
        size_bytes=len(content),
        recorded_at=datetime(2026, 5, 1, tzinfo=UTC),
    )


class ObjectStoreContract:
    def test_roundtrip_and_repeated_put(self, store: ListableStore) -> None:
        version = make_version()
        store.put(version, CONTENT)
        store.put(version, CONTENT)
        assert store.read(version) == CONTENT
        assert version.object_key in store.list_keys("tenant_alpha")

    def test_different_content_is_refused_and_original_stays(self, store: ListableStore) -> None:
        version = make_version()
        with pytest.raises(ValidationError):
            store.put(version, b"x" * len(CONTENT))
        with pytest.raises(NotFoundError):
            store.read(version)
        store.put(version, CONTENT)
        with pytest.raises(ValidationError):
            store.put(version, CONTENT + b" changed")
        assert store.read(version) == CONTENT

    def test_new_version_does_not_touch_the_old_one(self, store: ListableStore) -> None:
        first, changed = make_version(), CONTENT + b" amended"
        second = replace(
            make_version(changed), document_id=first.document_id, version_id="v2", supersedes="v1"
        )
        store.put(first, CONTENT)
        store.put(second, changed)
        assert (store.read(first), store.read(second)) == (CONTENT, changed)

    @pytest.mark.parametrize("stored", [b"y" * len(CONTENT), CONTENT[:-1], CONTENT + b"!"])
    def test_changed_bytes_are_never_returned_or_repaired_silently(
        self, store: ListableStore, corrupt: Corrupt, stored: bytes
    ) -> None:
        version = make_version()
        store.put(version, CONTENT)
        corrupt(version.object_key, stored)
        with pytest.raises(UpstreamDataError):
            store.read(version)
        with pytest.raises(UpstreamDataError):
            store.put(version, CONTENT)

    def test_other_tenant_cannot_read_or_list(self, store: ListableStore) -> None:
        version = make_version()
        store.put(version, CONTENT)
        with pytest.raises(NotFoundError):
            store.read(replace(version, tenant_id="tenant_beta"))
        assert version.object_key not in store.list_keys("tenant_beta")
        assert version.object_key not in store.list_keys("tenant_alph")

    @pytest.mark.parametrize("tenant_id", ["", "../tenant_beta", "tenant/x", "."])
    def test_listing_rejects_unsafe_tenants(self, store: ListableStore, tenant_id: str) -> None:
        with pytest.raises(ValidationError):
            store.list_keys(tenant_id)

    def test_concurrent_writers_leave_one_valid_original(self, store: ListableStore) -> None:
        version = make_version()
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda _: store.put(version, CONTENT), range(8)))
        assert store.read(version) == CONTENT
        assert store.list_keys("tenant_alpha").count(version.object_key) == 1
