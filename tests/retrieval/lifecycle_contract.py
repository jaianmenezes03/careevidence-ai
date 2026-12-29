"""How a search index is built, published, undone and cleaned, whatever engine holds it.

Subclass ``LifecycleContract`` and give a ``store`` fixture: an empty store for patients that
uses ``ENCODER``.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from careevidence.domain.errors import (
    DeletionFuseError,
    UpstreamDataError,
    UpstreamUnavailableError,
)
from careevidence.domain.fhir import FhirReference
from careevidence.retrieval.contracts import Hit, IndexedChunk, Leg, SearchQuery
from careevidence.retrieval.embeddings import EmbeddedChunk, InMemoryEmbeddingCache
from careevidence.retrieval.index_lifecycle import (
    IndexManifest,
    IndexPublisher,
    IndexStore,
    Published,
    SmokeQuery,
    Withdrawal,
)
from careevidence.retrieval.ports import RetrieverPort
from careevidence.retrieval.scope import PatientSearchScope, PatientSource
from tests.retrieval.builders import HashEncoder, indexed, pointer
from tests.retrieval.retriever_contract import (
    NOW,
    QUERY,
    TICK,
    patient_scope,
    patient_world,
    visible,
)

type Store = IndexStore[PatientSearchScope]

ENCODER = HashEncoder(dimension=32)
SCOPE = patient_scope("tenant_a", "patient_1")
SMOKE = [SmokeQuery(SCOPE, QUERY, "tenant_a_patient_1_new")]
WORLD = patient_world()
EXTRA = indexed(
    "extra", PatientSource("tenant_a", "patient_1", pointer("doc.10", 1, NOW, NOW), "letter")
)
LETTER = FhirReference.parse("DocumentReference/doc.1")


def publisher(store: Store) -> IndexPublisher[PatientSearchScope]:
    return IndexPublisher(store, ENCODER, InMemoryEmbeddingCache())


def answers(store: Store, scope: PatientSearchScope = SCOPE) -> list[tuple[Hit, ...]]:
    """What a new reader of the index in use gets, on both legs."""
    live = store.published().live
    assert live is not None
    return [store.reader(live).search(scope, QUERY, leg, 100).hits for leg in Leg]


def items(hits: Sequence[Hit]) -> set[IndexedChunk]:
    return {hit.item for hit in hits}


def document(hit: Hit) -> str:
    assert isinstance(hit.item.source, PatientSource)
    return str(hit.item.source.pointer.reference.unversioned())


class Faulty:
    """A store that fails at one call, before or after the engine did the work."""

    def __init__(self, store: Store, step: str, *, after: bool = False) -> None:
        self._store = store
        self._step = step
        self._after = after

    def _call(self, name: str, *args: Any) -> Any:
        if name == self._step and not self._after:
            raise UpstreamUnavailableError
        result = getattr(self._store, name)(*args)
        if name == self._step:
            raise UpstreamUnavailableError
        return result

    def published(self) -> Published:
        return self._store.published()

    def names(self) -> frozenset[str]:
        return self._store.names()

    def create(self, build_id: str, manifest: IndexManifest) -> str:
        name: str = self._call("create", build_id, manifest)
        return name

    def add(self, name: str, chunks: Sequence[EmbeddedChunk]) -> None:
        self._call("add", name, chunks)

    def refresh(self, name: str) -> None:
        self._call("refresh", name)

    def contents(self, name: str) -> Iterator[IndexedChunk]:
        yield from self._call("contents", name)

    def reader(self, name: str) -> RetrieverPort[PatientSearchScope]:
        opened: RetrieverPort[PatientSearchScope] = self._call("reader", name)
        return opened

    def switch(self, before: Published, after: Published) -> None:
        self._call("switch", before, after)

    def withdraw(self, name: str, withdrawal: Withdrawal) -> int:
        count: int = self._call("withdraw", name, withdrawal)
        return count

    def drop(self, name: str) -> None:
        self._call("drop", name)


class LifecycleContract:
    def test_a_published_index_answers_and_the_old_one_is_kept(self, store: Store) -> None:
        assert store.published() == Published(None, None)
        first = publisher(store).publish("b1", WORLD, SMOKE)
        assert store.published() == Published(first, None)
        assert [items(hits) for hits in answers(store)] == [visible(WORLD, SCOPE)] * 2

        second = publisher(store).publish("b2", [*WORLD, EXTRA], SMOKE)
        assert store.published() == Published(second, first)
        assert all(EXTRA in items(hits) for hits in answers(store))
        third = publisher(store).publish("b3", WORLD, SMOKE)
        assert store.published() == Published(third, second)
        assert store.names() == {first, second, third}

    def test_a_rollback_restores_the_earlier_results_exactly(self, store: Store) -> None:
        first = publisher(store).publish("b1", WORLD, SMOKE)
        earlier = answers(store)
        publisher(store).publish("b2", [*WORLD, EXTRA], SMOKE)
        assert answers(store) != earlier
        assert publisher(store).rollback() == first
        assert answers(store) == earlier
        assert store.published() == Published(first, None)
        with pytest.raises(UpstreamDataError):
            publisher(store).rollback()

    def test_an_open_reader_stays_on_its_index(self, store: Store) -> None:
        first = publisher(store).publish("b1", WORLD, SMOKE)
        reader = store.reader(first)
        before = reader.search(SCOPE, QUERY, Leg.LEXICAL, 100)
        publisher(store).publish("b2", [*WORLD, EXTRA], SMOKE)
        assert reader.search(SCOPE, QUERY, Leg.LEXICAL, 100) == before

    @pytest.mark.parametrize("after", [False, True])
    @pytest.mark.parametrize("step", ["create", "add", "refresh", "contents", "reader"])
    def test_a_failure_before_the_switch_leaves_the_old_index_in_use(
        self, store: Store, step: str, after: bool
    ) -> None:
        first = publisher(store).publish("b1", WORLD, SMOKE)
        earlier = answers(store)
        with pytest.raises(UpstreamUnavailableError):
            publisher(Faulty(store, step, after=after)).publish("b2", [*WORLD, EXTRA], SMOKE)
        assert store.published() == Published(first, None)
        assert answers(store) == earlier
        if step != "create":  # the name was never returned, so only prune can find the index
            assert store.names() == {first}
        publisher(store).prune()
        assert store.names() == {first}

    def test_a_failed_switch_changes_nothing_and_a_late_error_is_recognized(
        self, store: Store
    ) -> None:
        first = publisher(store).publish("b1", WORLD, SMOKE)
        with pytest.raises(UpstreamUnavailableError):
            publisher(Faulty(store, "switch")).publish("b2", WORLD, SMOKE)
        assert store.published().live == first
        assert len(store.names()) == 2  # after a switch was tried, nothing is removed

        third = publisher(Faulty(store, "switch", after=True)).publish("b3", WORLD, SMOKE)
        assert store.published() == Published(third, first)
        assert publisher(Faulty(store, "switch", after=True)).rollback() == first

    def test_a_switch_from_a_state_that_changed_is_refused_as_a_whole(self, store: Store) -> None:
        first = publisher(store).publish("b1", WORLD, SMOKE)
        second = publisher(store).publish("b2", WORLD, SMOKE)
        true = Published(second, first)
        for stale in (Published(first, None), Published(first, second)):
            with pytest.raises(UpstreamUnavailableError):
                store.switch(stale, Published(first, second))
            assert store.published() == true

    def test_a_build_id_is_used_once(self, store: Store) -> None:
        first = publisher(store).publish("b1", WORLD, SMOKE)
        with pytest.raises(UpstreamUnavailableError):
            publisher(store).publish("b1", [*WORLD, EXTRA], SMOKE)
        assert store.published() == Published(first, None)
        assert set(store.contents(first)) == set(WORLD)

    def test_a_smoke_query_without_its_chunk_stops_the_publication(self, store: Store) -> None:
        wrong = [replace(SMOKE[0], expected_chunk_id="tenant_a_patient_2_new")]
        no_words = [replace(SMOKE[0], query=SearchQuery("sign"))]
        # "sign" is close to "signed" for vectors, but it is another word.
        for smoke in (wrong, no_words):
            with pytest.raises(UpstreamDataError):
                publisher(store).publish("b1", WORLD, smoke)
            assert store.published() == Published(None, None)
            assert store.names() == frozenset()

    @pytest.mark.security
    def test_a_withdrawn_document_disappears_and_does_not_come_back(self, store: Store) -> None:
        publisher(store).publish("b1", WORLD, SMOKE)
        publisher(store).publish("b2", [*WORLD, EXTRA], SMOKE)
        at = NOW + timedelta(hours=1)
        neighbour = patient_scope("tenant_a", "patient_2", at)
        others = [items(hits) for hits in answers(store, neighbour)]
        withdrawal = Withdrawal("tenant_a", "patient_1", LETTER, at)
        assert publisher(store).withdraw(withdrawal) == 2  # one chunk in each index
        assert publisher(store).withdraw(withdrawal) == 0

        later = patient_scope("tenant_a", "patient_1", at)
        for _ in range(2):
            assert all(answers(store, later))
            for hits in answers(store, later):
                documents = {document(h) for h in hits}
                assert str(LETTER) not in documents
                assert "DocumentReference/doc.2" in documents
            # A search for an earlier moment still sees what was known then.
            just_before = patient_scope("tenant_a", "patient_1", at - TICK)
            for hits in answers(store, just_before):
                assert str(LETTER) in {document(h) for h in hits}
            assert others == [items(hits) for hits in answers(store, neighbour)]
            if store.published().previous is not None:
                publisher(store).rollback()

    def test_a_withdrawal_older_than_a_version_is_refused(self, store: Store) -> None:
        publisher(store).publish("b1", WORLD, SMOKE)
        with pytest.raises(UpstreamDataError):
            publisher(store).withdraw(Withdrawal("tenant_a", "patient_1", LETTER, NOW - TICK))
        assert [items(hits) for hits in answers(store)] == [visible(WORLD, SCOPE)] * 2

    def test_an_empty_or_much_smaller_source_is_not_believed(self, store: Store) -> None:
        with pytest.raises(DeletionFuseError):
            publisher(store).publish("b0", [], SMOKE)
        first = publisher(store).publish("b1", WORLD, SMOKE)
        tenant_b_lost = [
            i
            for i in WORLD
            if not isinstance(i.source, PatientSource) or i.source.tenant_id != "tenant_b"
        ]
        for smaller in ([], WORLD[:3], tenant_b_lost):
            with pytest.raises(DeletionFuseError):
                publisher(store).publish("b2", smaller, SMOKE)
        assert store.published() == Published(first, None)
        assert store.names() == {first}

        # New chunks of the same sources are not a loss.
        again = [
            replace(i, chunk=replace(i.chunk, chunk_id=f"{i.chunk.chunk_id}_s2")) for i in WORLD
        ]
        smoke = [replace(SMOKE[0], expected_chunk_id="tenant_a_patient_1_new_s2")]
        publisher(store).publish("b2", again, smoke)

    def test_prune_removes_only_what_is_not_published(self, store: Store) -> None:
        names = [publisher(store).publish(f"b{n}", WORLD, SMOKE) for n in range(4)]
        assert publisher(store).prune() == tuple(names[:2])
        assert store.names() == set(names[2:])
        assert publisher(store).prune() == ()

    def test_the_index_is_read_back_whole(self, store: Store) -> None:
        name = publisher(store).publish("b1", WORLD, SMOKE)
        found = list(store.contents(name))
        assert (len(found), set(found)) == (len(WORLD), set(WORLD))
