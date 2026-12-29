"""The index lifecycle in memory, and the checks that need a store that misbehaves."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import replace

import pytest

from careevidence.domain.errors import (
    UpstreamDataError,
    UpstreamUnavailableError,
    ValidationError,
)
from careevidence.domain.fhir import FhirReference
from careevidence.retrieval.contracts import IndexedChunk
from careevidence.retrieval.embeddings import EmbeddedChunk
from careevidence.retrieval.index_lifecycle import (
    IndexManifest,
    Published,
    Withdrawal,
)
from careevidence.retrieval.scope import PatientSearchScope, PatientSource
from tests.retrieval.builders import ExactRetriever, sha
from tests.retrieval.lifecycle_contract import (
    EXTRA,
    LETTER,
    SMOKE,
    WORLD,
    Faulty,
    LifecycleContract,
    publisher,
)
from tests.retrieval.retriever_contract import NOW, policy_world


class MemoryStore:
    """The rules of the real store, over dictionaries."""

    def __init__(self) -> None:
        self.indexes: dict[str, dict[str, IndexedChunk]] = {}
        self.state = Published(None, None)

    def published(self) -> Published:
        return self.state

    def names(self) -> frozenset[str]:
        return frozenset(self.indexes)

    def create(self, build_id: str, manifest: IndexManifest) -> str:
        if build_id in self.indexes:
            raise UpstreamUnavailableError
        self.indexes[build_id] = {}
        return build_id

    def add(self, name: str, chunks: Sequence[EmbeddedChunk]) -> None:
        self.indexes[name].update({c.item.chunk.chunk_id: c.item for c in chunks})

    def refresh(self, name: str) -> None:
        assert name in self.indexes

    def contents(self, name: str) -> Iterator[IndexedChunk]:
        yield from list(self.indexes[name].values())

    def reader(self, name: str) -> ExactRetriever[PatientSearchScope]:
        return ExactRetriever(self.indexes[name].values())

    def switch(self, before: Published, after: Published) -> None:
        if before != self.state:
            raise UpstreamUnavailableError
        self.state = after

    def withdraw(self, name: str, withdrawal: Withdrawal) -> int:
        open_versions = {}
        for key, item in self.indexes[name].items():
            source = item.source
            assert isinstance(source, PatientSource)
            owner = (source.tenant_id, source.patient_id, source.pointer.reference.unversioned())
            if owner != (withdrawal.tenant_id, withdrawal.patient_id, withdrawal.document):
                continue
            if source.pointer.recorded_at > withdrawal.at:
                raise UpstreamDataError
            if source.superseded_at is None or source.superseded_at > withdrawal.at:
                open_versions[key] = replace(
                    item, source=replace(source, superseded_at=withdrawal.at)
                )
        self.indexes[name].update(open_versions)
        return len(open_versions)

    def drop(self, name: str) -> None:
        del self.indexes[name]


@pytest.fixture
def store() -> MemoryStore:
    return MemoryStore()


class TestLifecycleInMemory(LifecycleContract):
    pass


@pytest.mark.security
@pytest.mark.parametrize("fault", ["lost", "extra", "changed"])
def test_an_index_that_differs_from_what_was_sent_is_never_published(fault: str) -> None:
    class Damaged(MemoryStore):
        def refresh(self, name: str) -> None:
            chunks = self.indexes[name]
            if fault == "extra":
                chunks["extra"] = EXTRA
                return
            key = "tenant_b_patient_1_new"
            item = chunks.pop(key)
            if fault == "changed":
                source = item.source
                assert isinstance(source, PatientSource)
                chunks[key] = replace(item, source=replace(source, patient_id="patient_2"))

    store = Damaged()
    with pytest.raises(UpstreamDataError):
        publisher(store).publish("b1", WORLD, SMOKE)
    assert (store.state, store.indexes) == (Published(None, None), {})


def test_a_rollback_to_an_index_of_another_model_is_refused(store: MemoryStore) -> None:
    publisher(store).publish("b1", WORLD, SMOKE)
    publisher(store).publish("b2", WORLD, SMOKE)
    with pytest.raises(UpstreamUnavailableError):
        publisher(Faulty(store, "reader")).rollback()
    assert store.state == Published("b2", "b1")


def test_a_failed_cleanup_does_not_hide_the_first_error() -> None:
    class Stuck(MemoryStore):
        def refresh(self, name: str) -> None:
            raise UpstreamDataError

        def drop(self, name: str) -> None:
            raise UpstreamUnavailableError

    store = Stuck()
    with pytest.raises(UpstreamDataError):
        publisher(store).publish("b1", WORLD, SMOKE)
    assert store.names() == {"b1"}


def test_invalid_requests_are_refused_before_any_change(store: MemoryStore) -> None:
    with pytest.raises(ValidationError):
        publisher(store).publish("b1", WORLD, [])
    with pytest.raises(ValidationError):
        publisher(store).publish("b1", [*WORLD, WORLD[0]], SMOKE)
    assert store.indexes == {}
    versioned = FhirReference.parse("DocumentReference/doc.1/_history/1")
    for change in (
        {"document": versioned},
        {"at": NOW.replace(tzinfo=None)},
        {"tenant_id": "a/b"},
        {"patient_id": ""},
    ):
        with pytest.raises(ValidationError):
            replace(Withdrawal("tenant_a", "patient_1", LETTER, NOW), **change)


def test_the_manifest_depends_on_content_not_on_order() -> None:
    manifest = IndexManifest.of(WORLD)
    assert manifest == IndexManifest.of(WORLD[::-1])
    assert (manifest.chunk_count, manifest.splitter_versions) == (len(WORLD), ("test",))
    assert manifest.source_count == len(WORLD) - 6  # three families share one source each
    first, *rest = WORLD
    assert isinstance(first.source, PatientSource)
    new_pointer = replace(first.source.pointer, content_sha256=sha("other"))
    for changed in (
        replace(first, chunk=replace(first.chunk, chunk_hash=sha("other"))),
        replace(first, chunk=replace(first.chunk, chunk_id="other")),
        replace(first, source=replace(first.source, pointer=new_pointer)),
        replace(first, source=replace(first.source, patient_id="patient_9")),
    ):
        assert IndexManifest.of([changed, *rest]).content_sha256 != manifest.content_sha256
    assert IndexManifest.of(policy_world()).source_count == 4
