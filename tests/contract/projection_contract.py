"""Behavior every projection backend must have. Provide ``store``, ``documents`` and ``events``."""

from __future__ import annotations

import hashlib
import uuid
from datetime import timedelta

import pytest

from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.adapters.projections.memory import InMemoryProjectionStore
from careevidence.application.projections import (
    ProjectDocumentsUseCase,
    ReconcileProjectionUseCase,
    project_document,
)
from careevidence.domain.documents import DocumentState
from careevidence.domain.fhir import FhirScope
from careevidence.domain.ports import ProjectionEventSource, ProjectionStore
from careevidence.domain.projections import (
    DocumentKey,
    PendingProjection,
    ProjectedEntity,
    ProjectionKind,
    ProjectionLag,
    ProjectionRecord,
)
from tests.contract.document_repository_contract import (
    NOW,
    make_parsed,
    make_version,
    new_scope,
    store_everything,
)

KIND = ProjectionKind.FHIR_RESOURCE


def entity(entity_id: str, version: int, *values: str, tombstoned: bool = False) -> ProjectedEntity:
    records = tuple(
        ProjectionRecord(KIND, f"r{i}", {"text": value, "nested": {"items": [1, None, True]}})
        for i, value in enumerate(values)
    )
    return ProjectedEntity(entity_id, version, records, tombstoned)


class ReplayedEvents:
    """Deliver chosen events of one document, in any order and any number of times."""

    def __init__(self, order: list[PendingProjection]) -> None:
        self._order = order
        self.acknowledged: list[str] = []

    def pending(
        self, backend: str, after: PendingProjection | None, limit: int
    ) -> list[PendingProjection]:
        return self._order if after is None else []

    def acknowledge(self, backend: str, event_id: str) -> None:
        self.acknowledged.append(event_id)

    def lag(self, backend: str) -> ProjectionLag:
        raise NotImplementedError

    def documents(self, after: DocumentKey | None, limit: int) -> list[DocumentKey]:
        keys = {event.key for event in self._order if event.key is not None}
        return sorted(keys, key=lambda key: key.document_id) if after is None else []


def pending_of(
    events: ProjectionEventSource, backend: str, document_id: str
) -> list[PendingProjection]:
    found: list[PendingProjection] = []
    while page := events.pending(backend, found[-1] if found else None, 7):
        found += page
    return [e for e in found if e.key is not None and e.key.document_id == document_id]


def _shuffled(events: list[PendingProjection], seed: int) -> list[PendingProjection]:
    def key(item: tuple[int, PendingProjection]) -> str:
        return hashlib.sha256(f"{seed}/{item[0]}".encode()).hexdigest()

    return [event for _, event in sorted(enumerate(events), key=key)]


def full_document(documents: SqlDocumentRepository, scope: FhirScope) -> str:
    """A document with chunks and a second version: every kind of event but the last."""
    first = store_everything(documents, scope)
    documents.set_state(scope, first.document_id, "v1", DocumentState.UNEMBEDDED)
    second = make_version(
        scope,
        "two",
        document_id=first.document_id,
        version_id="v2",
        supersedes="v1",
        recorded_at=first.recorded_at + timedelta(hours=1),
    )
    documents.add_version(scope, second)
    documents.save_parsed(scope, first.document_id, "v2", make_parsed("Second version."))
    return first.document_id


class ProjectionStoreContract:
    def test_an_entity_is_read_back_equal(self, store: ProjectionStore) -> None:
        scope = new_scope()
        given = entity("Condition/one", 1, "é ☃", "b")
        assert store.get(scope, given.entity_id) is None
        assert store.apply(scope, given)
        assert store.get(scope, given.entity_id) == given

    def test_only_a_newer_version_replaces_the_whole_entity(self, store: ProjectionStore) -> None:
        scope = new_scope()
        assert store.apply(scope, entity("e", 2, "old", "old"))
        for version in (1, 2):
            assert not store.apply(scope, entity("e", version, "late"))
        assert store.get(scope, "e") == entity("e", 2, "old", "old")
        assert store.apply(scope, entity("e", 5, "new"))
        assert store.get(scope, "e") == entity("e", 5, "new")

    def test_a_late_event_does_not_revive_a_tombstone(self, store: ProjectionStore) -> None:
        scope = new_scope()
        store.apply(scope, entity("e", 1, "text"))
        assert store.apply(scope, entity("e", 3, tombstoned=True))
        assert not store.apply(scope, entity("e", 2, "late"))
        assert not store.repair(scope, entity("e", 2, "late"))
        assert store.get(scope, "e") == entity("e", 3, tombstoned=True)
        assert store.find(scope, KIND) == ()

    def test_a_repair_replaces_the_same_version_and_never_a_newer_one(
        self, store: ProjectionStore
    ) -> None:
        scope = new_scope()
        store.apply(scope, entity("e", 2, "damaged"))
        assert store.repair(scope, entity("e", 2, "right"))
        assert store.get(scope, "e") == entity("e", 2, "right")
        assert not store.repair(scope, entity("e", 1, "older"))
        assert store.get(scope, "e") == entity("e", 2, "right")

    def test_records_are_found_by_kind_in_a_stable_order(self, store: ProjectionStore) -> None:
        scope = new_scope()
        store.apply(scope, entity("b", 1, "3"))
        store.apply(scope, entity("a", 1, "1", "2"))
        assert [r.body["text"] for r in store.find(scope, KIND)] == ["1", "2", "3"]
        assert store.find(scope, ProjectionKind.CHUNK) == ()

    @pytest.mark.parametrize("seed", range(5))
    def test_shuffled_repeated_and_late_events_end_in_the_same_state(
        self,
        store: ProjectionStore,
        documents: SqlDocumentRepository,
        events: ProjectionEventSource,
        seed: int,
    ) -> None:
        scope = new_scope()
        document_id = full_document(documents, scope)
        delivered = pending_of(events, f"b{uuid.uuid4().hex[:20]}", document_id)
        assert len(delivered) >= 6
        order = _shuffled(delivered * 3, seed)
        replay = ReplayedEvents(order)
        ProjectDocumentsUseCase(replay, documents, store).execute()
        expected = project_document(documents.read_snapshot(scope, document_id))
        assert store.get(scope, document_id) == expected
        assert {r.kind for r in expected.records} == {
            ProjectionKind.DOCUMENT_VERSION,
            ProjectionKind.CHUNK,
        }
        assert replay.acknowledged == [event.event_id for event in order]

        documents.tombstone(scope, document_id, NOW)
        waiting = pending_of(events, f"b{uuid.uuid4().hex[:20]}", document_id)
        last = max(waiting, key=lambda event: event.projection_version)
        ProjectDocumentsUseCase(ReplayedEvents([last, *order]), documents, store).execute()
        withdrawn = store.get(scope, document_id)
        assert withdrawn is not None and withdrawn.tombstoned and withdrawn.records == ()
        assert store.find(scope, ProjectionKind.CHUNK) == ()

    def test_a_rebuild_equals_the_incremental_result(
        self,
        store: ProjectionStore,
        documents: SqlDocumentRepository,
        events: ProjectionEventSource,
    ) -> None:
        scope = new_scope()
        incremental = InMemoryProjectionStore()
        document_id = full_document(documents, scope)
        withdrawn = full_document(documents, scope)
        documents.tombstone(scope, withdrawn, NOW)
        found = [
            event
            for name in (document_id, withdrawn)
            for event in pending_of(events, incremental.name, name)
        ]
        ProjectDocumentsUseCase(ReplayedEvents(found), documents, incremental).execute()

        replay = ReplayedEvents(found)
        report = ReconcileProjectionUseCase(replay, documents, store).execute()
        assert (report.checked, report.repaired) == (2, 2)
        for name in (document_id, withdrawn):
            assert store.get(scope, name) == incremental.get(scope, name) is not None
        assert store.find(scope, ProjectionKind.CHUNK) == incremental.find(
            scope, ProjectionKind.CHUNK
        )
        again = ReconcileProjectionUseCase(replay, documents, store).execute()
        assert (again.checked, again.repaired) == (2, 0)


class ProjectionEventContract:
    """The outbox as the backends see it. Provide ``documents`` and ``events``."""

    def test_each_backend_has_its_own_receipts(
        self, documents: SqlDocumentRepository, events: ProjectionEventSource
    ) -> None:
        one, two = (f"b{uuid.uuid4().hex[:20]}" for _ in range(2))
        document_id = full_document(documents, new_scope())
        waiting = pending_of(events, one, document_id)
        assert sorted(e.projection_version for e in waiting) == list(range(1, len(waiting) + 1))
        before = events.lag(one)
        events.acknowledge(one, waiting[0].event_id)
        events.acknowledge(one, waiting[0].event_id)
        assert len(pending_of(events, one, document_id)) == len(waiting) - 1
        assert len(pending_of(events, two, document_id)) == len(waiting)
        after = events.lag(one)
        assert before.pending_events - after.pending_events == 1
        assert before.oldest_pending_at is not None

    def test_every_document_is_listed_once(
        self, documents: SqlDocumentRepository, events: ProjectionEventSource
    ) -> None:
        scopes = [new_scope("tenant_alpha"), new_scope("tenant_beta"), new_scope("tenant_alpha")]
        wanted = {
            DocumentKey(s.tenant_id, s.patient_id, full_document(documents, s)) for s in scopes
        }
        found: list[DocumentKey] = []
        while page := events.documents(found[-1] if found else None, 2):
            found += page
        assert len(set(found)) == len(found)
        assert wanted <= set(found)
