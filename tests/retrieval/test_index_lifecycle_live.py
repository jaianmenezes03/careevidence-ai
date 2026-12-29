"""The index lifecycle on the real engine. Run ``uv run poe search-up`` first."""

from __future__ import annotations

import os
from collections.abc import Iterator
from uuid import uuid4

import pytest

from careevidence.adapters.search.opensearch import open_opensearch
from careevidence.adapters.search.opensearch_documents import IndexKind
from careevidence.adapters.search.opensearch_index import OpenSearchIndexStore
from careevidence.domain.errors import UpstreamDataError
from careevidence.retrieval.index_lifecycle import Published
from careevidence.retrieval.scope import PatientSearchScope
from tests.retrieval.builders import HashEncoder
from tests.retrieval.lifecycle_contract import (
    ENCODER,
    SMOKE,
    WORLD,
    LifecycleContract,
    publisher,
)

pytestmark = pytest.mark.integration

URL = f"http://127.0.0.1:{os.environ.get('OPENSEARCH_PORT', '9200')}"


@pytest.fixture
def store() -> Iterator[OpenSearchIndexStore[PatientSearchScope]]:
    alias = f"h3-test-{uuid4().hex[:12]}"
    with open_opensearch(URL) as client:
        opened: OpenSearchIndexStore[PatientSearchScope] = OpenSearchIndexStore(
            client, alias, IndexKind.PATIENT, ENCODER
        )
        yield opened
        for name in opened.names():
            opened.drop(name)


class TestLifecycleOnOpenSearch(LifecycleContract):
    pass


def test_a_rollback_to_another_model_is_refused(
    store: OpenSearchIndexStore[PatientSearchScope],
) -> None:
    first = publisher(store).publish("b1", WORLD, SMOKE)
    second = publisher(store).publish("b2", WORLD, SMOKE)
    other: OpenSearchIndexStore[PatientSearchScope] = OpenSearchIndexStore(
        store.client, store.alias, IndexKind.PATIENT, HashEncoder("hash@2", dimension=32)
    )
    with pytest.raises(UpstreamDataError):
        publisher(other).rollback()
    assert store.published() == Published(second, first)
