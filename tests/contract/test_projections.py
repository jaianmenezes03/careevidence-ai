"""Projection tests without a server: the contract in memory and on SQLite, and the consumer."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, delete, select, update

from careevidence.adapters.db import (
    build_engine,
    document_version_table,
    metadata,
    outbox_event_table,
    projection_receipt_table,
    projection_record_table,
)
from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.adapters.projections.events import SqlProjectionEventSource
from careevidence.adapters.projections.memory import InMemoryProjectionStore
from careevidence.adapters.projections.postgres import SqlProjectionStore
from careevidence.application.projections import (
    ProjectDocumentsUseCase,
    ReconcileProjectionUseCase,
    project_document,
)
from careevidence.domain.errors import UpstreamDataError, UpstreamUnavailableError, ValidationError
from careevidence.domain.fhir import FhirScope
from careevidence.domain.projections import ProjectedEntity
from tests.contract.document_repository_contract import (
    FixedClock,
    make_version,
    new_scope,
    seed_tenants,
)
from tests.contract.projection_contract import (
    ProjectionEventContract,
    ProjectionStoreContract,
    full_document,
)

pytestmark = pytest.mark.contract


@pytest.fixture
def raw(tmp_path: Path) -> Iterator[Engine]:
    engine = build_engine(f"sqlite+pysqlite:///{tmp_path / 'projections.sqlite3'}")
    metadata.create_all(engine)
    seed_tenants(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def documents(raw: Engine) -> SqlDocumentRepository:
    return SqlDocumentRepository(raw, FixedClock())


@pytest.fixture
def events(raw: Engine) -> SqlProjectionEventSource:
    return SqlProjectionEventSource(raw, FixedClock())


class TestInMemory(ProjectionStoreContract):
    @pytest.fixture
    def store(self) -> InMemoryProjectionStore:
        return InMemoryProjectionStore()


class TestSqlite(ProjectionStoreContract, ProjectionEventContract):
    @pytest.fixture
    def store(self, raw: Engine) -> SqlProjectionStore:
        return SqlProjectionStore(raw)


class _FailsOnce(InMemoryProjectionStore):
    """Stop before or after the write, as a killed process would."""

    def __init__(self, *, after_write: bool) -> None:
        super().__init__()
        self._after_write = after_write
        self._failed = False

    def apply(self, scope: FhirScope, entity: ProjectedEntity) -> bool:
        if self._failed:
            return super().apply(scope, entity)
        self._failed = True
        if self._after_write:
            super().apply(scope, entity)
        raise UpstreamUnavailableError


@pytest.mark.parametrize("after_write", [False, True])
def test_a_crash_leaves_the_event_pending_and_the_next_run_ends_equal(
    documents: SqlDocumentRepository, events: SqlProjectionEventSource, after_write: bool
) -> None:
    scope = new_scope()
    document_id = full_document(documents, scope)
    store = _FailsOnce(after_write=after_write)
    consumer = ProjectDocumentsUseCase(events, documents, store)
    waiting = consumer.lag().pending_events
    with pytest.raises(UpstreamUnavailableError):
        consumer.execute()
    assert consumer.lag().pending_events == waiting
    report = consumer.execute()
    assert report.applied + report.current == waiting
    assert consumer.lag().pending_events == 0
    assert consumer.lag().oldest_pending_at is None
    expected = project_document(documents.read_snapshot(scope, document_id))
    assert store.get(scope, document_id) == expected


def test_an_event_that_cannot_be_read_waits_and_stops_a_rebuild(
    documents: SqlDocumentRepository, events: SqlProjectionEventSource, raw: Engine
) -> None:
    documents.add_version(scope := new_scope(), version := make_version(scope))
    with raw.begin() as connection:
        connection.execute(update(outbox_event_table).values(schema_version=99))
    store = InMemoryProjectionStore()
    report = ProjectDocumentsUseCase(events, documents, store).execute()
    assert (report.applied, report.current, report.unreadable) == (0, 0, 1)
    assert store.get(scope, version.document_id) is None
    assert events.lag(store.name).pending_events == 1
    with pytest.raises(UpstreamDataError):
        ReconcileProjectionUseCase(events, documents, store).execute()


class _RefusesOne(InMemoryProjectionStore):
    """Refuse one document, as MongoDB does with a record over its limit."""

    refused = ""

    def apply(self, scope: FhirScope, entity: ProjectedEntity) -> bool:
        self._check(entity)
        return super().apply(scope, entity)

    def repair(self, scope: FhirScope, entity: ProjectedEntity) -> bool:
        self._check(entity)
        return super().repair(scope, entity)

    def _check(self, entity: ProjectedEntity) -> None:
        if entity.entity_id == self.refused:
            raise ValidationError("A projected record is too large.")


def test_a_refused_document_does_not_stop_the_other_patients(
    documents: SqlDocumentRepository, events: SqlProjectionEventSource
) -> None:
    bad, good = new_scope(), new_scope()
    store = _RefusesOne()
    store.refused = full_document(documents, bad)
    accepted = full_document(documents, good)
    waiting = events.lag(store.name).pending_events
    consumer = ProjectDocumentsUseCase(events, documents, store)

    report = consumer.execute()
    assert report.failed == waiting // 2 == consumer.lag().pending_events
    assert store.get(bad, store.refused) is None
    expected = project_document(documents.read_snapshot(good, accepted))
    assert store.get(good, accepted) == expected
    compared = ReconcileProjectionUseCase(events, documents, store).execute()
    assert (compared.checked, compared.repaired, compared.failed) == (2, 0, 1)

    # Nothing was lost: the events are applied once the cause is gone.
    store.refused = ""
    assert consumer.execute().failed == 0
    assert consumer.lag().pending_events == 0


def test_a_damaged_document_does_not_stop_the_other_patients(
    documents: SqlDocumentRepository, events: SqlProjectionEventSource, raw: Engine
) -> None:
    damaged = full_document(documents, new_scope())
    accepted = full_document(documents, good := new_scope())
    table = document_version_table
    with raw.begin() as connection:
        first = (table.c.document_id == damaged) & (table.c.version_id == "v1")
        connection.execute(update(table).where(first).values(media_type=""))
    store = InMemoryProjectionStore()
    assert ProjectDocumentsUseCase(events, documents, store).execute().failed > 0
    expected = project_document(documents.read_snapshot(good, accepted))
    assert store.get(good, accepted) == expected


def test_a_damaged_copy_is_found_and_repaired(
    documents: SqlDocumentRepository, events: SqlProjectionEventSource, raw: Engine
) -> None:
    scope = new_scope()
    document_id = full_document(documents, scope)
    store = SqlProjectionStore(raw)
    ProjectDocumentsUseCase(events, documents, store).execute()
    whole = store.get(scope, document_id)
    reconcile = ReconcileProjectionUseCase(events, documents, store)
    assert reconcile.execute().repaired == 0
    with raw.begin() as connection:
        connection.execute(delete(projection_record_table))
    assert store.get(scope, document_id) != whole
    assert reconcile.execute().repaired == 1
    assert store.get(scope, document_id) == whole


def test_a_projection_does_not_touch_the_mark_of_the_workflows(
    documents: SqlDocumentRepository, events: SqlProjectionEventSource, raw: Engine
) -> None:
    full_document(documents, new_scope())
    ProjectDocumentsUseCase(events, documents, SqlProjectionStore(raw)).execute()
    with raw.connect() as connection:
        marks = connection.execute(select(outbox_event_table.c.published_at)).scalars().all()
        receipts = connection.execute(select(projection_receipt_table)).all()
    assert set(marks) == {None}
    assert len(receipts) == len(marks)


def test_an_unknown_event_is_not_acknowledged(events: SqlProjectionEventSource) -> None:
    with pytest.raises(ValidationError):
        events.acknowledge("memory", "evt_missing")
