"""Behavior every ingestion run store must have. Provide ``store``, ``documents`` and ``raw``."""

from __future__ import annotations

import json
import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, insert, select, update

from careevidence.adapters.db import ingestion_run_table, outbox_event_table
from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.adapters.ingestion_runs import SqlIngestionRunStore
from careevidence.domain.errors import ValidationError
from careevidence.domain.ingestion_runs import (
    IngestionRequest,
    IngestionRunStatus,
    PendingIngestion,
)
from tests.contract.document_repository_contract import (
    NOW,
    events_of,
    make_parsed,
    make_version,
    new_scope,
)

REQUESTED, RUNNING = IngestionRunStatus.REQUESTED, IngestionRunStatus.RUNNING


def add_document(documents: SqlDocumentRepository) -> str:
    scope = new_scope()
    version = make_version(scope)
    documents.add_version(scope, version)
    return version.document_id


def all_pending(store: SqlIngestionRunStore, page: int = 2) -> list[PendingIngestion]:
    found: list[PendingIngestion] = []
    while events := store.pending(found[-1] if found else None, page):
        found += events
    return found


def pending_request(store: SqlIngestionRunStore, document_id: str) -> IngestionRequest:
    (request,) = [
        event.request
        for event in all_pending(store)
        if event.request is not None and event.request.document_id == document_id
    ]
    return request


def is_pending(store: SqlIngestionRunStore, event_id: str) -> bool:
    return event_id in {event.event_id for event in all_pending(store)}


def run_of(raw: Engine, run_id: str) -> Any:
    query = select(ingestion_run_table).where(ingestion_run_table.c.run_id == run_id)
    with raw.connect() as connection:
        return connection.execute(query).mappings().one()


def repeat_event(
    raw: Engine, request: IngestionRequest, delay: timedelta = timedelta(seconds=1)
) -> str:
    """Write a second event that asks for the same document version."""
    (event, *_) = events_of(raw, request.document_id)
    event_id = f"evt_{uuid.uuid4().hex}"
    row = {
        **event,
        "event_id": event_id,
        "projection_version": 99,
        "published_at": None,
        "created_at": NOW + delay,
    }
    with raw.begin() as connection:
        connection.execute(insert(outbox_event_table).values(row))
    return event_id


class IngestionRunStoreContract:
    def test_only_new_versions_are_pending(
        self, store: SqlIngestionRunStore, documents: SqlDocumentRepository, raw: Engine
    ) -> None:
        scope = new_scope()
        version = make_version(scope)
        documents.add_version(scope, version)
        documents.save_parsed(scope, version.document_id, "v1", make_parsed())
        request = pending_request(store, version.document_id)
        assert (request.tenant_id, request.patient_id) == (scope.tenant_id, scope.patient_id)
        assert request.content_sha256 == version.content_sha256
        assert request.event_id == events_of(raw, version.document_id)[0]["event_id"]

    def test_pages_return_every_event_once_and_oldest_first(
        self, store: SqlIngestionRunStore, documents: SqlDocumentRepository, raw: Engine
    ) -> None:
        # The clock is fixed, so all these events have the same time.
        added = {add_document(documents) for _ in range(5)}
        late = repeat_event(raw, pending_request(store, next(iter(added))), timedelta(days=1))
        found = all_pending(store)
        ids = [event.event_id for event in found]
        assert len(ids) == len(set(ids))
        assert added <= {event.request.document_id for event in found if event.request}
        assert ids[-1] == late

    def test_claiming_twice_creates_one_run(
        self, store: SqlIngestionRunStore, documents: SqlDocumentRepository, raw: Engine
    ) -> None:
        request = pending_request(store, add_document(documents))
        assert store.claim(request) is REQUESTED
        assert store.claim(request) is REQUESTED
        assert run_of(raw, request.run_id)["status"] == REQUESTED
        assert is_pending(store, request.event_id)

    def test_acceptance_publishes_the_event_and_runs_the_run(
        self, store: SqlIngestionRunStore, documents: SqlDocumentRepository, raw: Engine
    ) -> None:
        request = pending_request(store, add_document(documents))
        store.claim(request)
        store.mark_accepted(request)
        assert not is_pending(store, request.event_id)
        assert run_of(raw, request.run_id)["status"] == RUNNING
        assert events_of(raw, request.document_id)[0]["published_at"] is not None

    def test_a_second_active_run_of_a_version_is_refused(
        self, store: SqlIngestionRunStore, documents: SqlDocumentRepository, raw: Engine
    ) -> None:
        first = pending_request(store, add_document(documents))
        store.claim(first)
        store.mark_accepted(first)
        repeat_event(raw, first)
        second = pending_request(store, first.document_id)
        assert second.run_id != first.run_id
        assert store.claim(second) is None
        store.finish(first.run_id, IngestionRunStatus.FAILED)
        assert store.claim(second) is REQUESTED

    def test_a_final_state_is_never_replaced(
        self, store: SqlIngestionRunStore, documents: SqlDocumentRepository, raw: Engine
    ) -> None:
        request = pending_request(store, add_document(documents))
        store.claim(request)
        with pytest.raises(ValidationError):
            store.finish(request.run_id, RUNNING)
        store.finish(request.run_id, IngestionRunStatus.SUCCEEDED)
        store.finish(request.run_id, IngestionRunStatus.FAILED)
        store.mark_accepted(request)
        run = run_of(raw, request.run_id)
        assert run["status"] == IngestionRunStatus.SUCCEEDED
        assert run["finished_at"] is not None
        assert store.claim(request) is IngestionRunStatus.SUCCEEDED

    def test_active_runs_come_in_pages_without_the_finished_ones(
        self, store: SqlIngestionRunStore, documents: SqlDocumentRepository
    ) -> None:
        requests = [pending_request(store, add_document(documents)) for _ in range(5)]
        for request in requests:
            store.claim(request)
        store.finish(requests[0].run_id, IngestionRunStatus.CANCELED)
        found: list[IngestionRequest] = []
        while page := store.active(found[-1].run_id if found else "", 2):
            found += page
        mine = {request.event_id for request in requests}
        assert [r for r in found if r.event_id in mine] == sorted(
            requests[1:], key=lambda request: request.run_id
        )

    @pytest.mark.parametrize(
        "change",
        [
            {"schema_version": 2},
            {"payload_json": "not json"},
            {"payload_json": "[]"},
            {"payload_json": "{}"},
            {"payload_json": json.dumps({"patient_id": "Jane Doe"})},
        ],
    )
    def test_an_event_that_cannot_be_read_stays_visible(
        self,
        store: SqlIngestionRunStore,
        documents: SqlDocumentRepository,
        raw: Engine,
        change: dict[str, Any],
    ) -> None:
        event_id = events_of(raw, add_document(documents))[0]["event_id"]
        table = outbox_event_table
        with raw.begin() as connection:
            connection.execute(update(table).where(table.c.event_id == event_id).values(change))
        (event,) = [event for event in all_pending(store) if event.event_id == event_id]
        assert event.request is None
        # Leave nothing broken behind for the other tests of the same database.
        with raw.begin() as connection:
            connection.execute(
                update(table).where(table.c.event_id == event_id).values(published_at=NOW)
            )
