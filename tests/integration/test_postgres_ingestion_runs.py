"""The ingestion run store on real PostgreSQL, with the dispatcher login.

Run it with ``uv run poe postgres-up`` and ``uv run poe test-postgres``.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import ProgrammingError

from careevidence.adapters.db import UnsafeDatabaseRoleError
from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.adapters.ingestion_runs import SqlIngestionRunStore, open_ingestion_run_store
from careevidence.domain.ingestion_runs import IngestionRunStatus
from tests.contract.document_repository_contract import FixedClock
from tests.contract.ingestion_run_contract import (
    IngestionRunStoreContract,
    add_document,
    all_pending,
    pending_request,
    repeat_event,
)
from tests.integration.conftest import PostgresDatabase

pytestmark = pytest.mark.integration


@pytest.fixture
def raw(postgres: PostgresDatabase) -> Engine:
    return postgres.admin


@pytest.fixture
def documents(postgres: PostgresDatabase) -> SqlDocumentRepository:
    return SqlDocumentRepository(postgres.app, FixedClock())


@pytest.fixture
def store(postgres: PostgresDatabase) -> SqlIngestionRunStore:
    return SqlIngestionRunStore(postgres.dispatcher, FixedClock())


class TestPostgresStore(IngestionRunStoreContract):
    """The shared store contract with the grants and constraints of the migration."""


def test_parallel_claims_of_one_event_create_one_run(
    store: SqlIngestionRunStore, documents: SqlDocumentRepository, raw: Engine
) -> None:
    for _ in range(5):
        request = pending_request(store, add_document(documents))
        with ThreadPoolExecutor(8) as pool:
            statuses = list(pool.map(lambda _, r=request: store.claim(r), range(8)))
        assert set(statuses) == {IngestionRunStatus.REQUESTED}
        with raw.connect() as connection:
            count: int = connection.execute(
                text("SELECT count(*) FROM ingestion_run WHERE document_id = :id"),
                {"id": request.document_id},
            ).scalar_one()
        assert count == 1


def test_parallel_runs_of_one_version_leave_one_active(
    store: SqlIngestionRunStore, documents: SqlDocumentRepository, raw: Engine
) -> None:
    for _ in range(5):
        document_id = add_document(documents)
        repeat_event(raw, pending_request(store, document_id))
        requests = [
            event.request
            for event in all_pending(store)
            if event.request is not None and event.request.document_id == document_id
        ]
        assert len(requests) == 2
        with ThreadPoolExecutor(2) as pool:
            statuses = list(pool.map(store.claim, requests))
        assert sorted(statuses, key=str) == [None, IngestionRunStatus.REQUESTED]


def test_only_a_restricted_login_can_open_the_store(postgres: PostgresDatabase) -> None:
    def open_as(engine: Engine) -> SqlIngestionRunStore:
        url = engine.url.render_as_string(hide_password=False)
        return open_ingestion_run_store(url, FixedClock())

    open_as(postgres.dispatcher).pending(None, 1)
    for engine in (postgres.admin, postgres.owner):
        with pytest.raises(UnsafeDatabaseRoleError):
            open_as(engine)


@pytest.mark.parametrize(
    ("login", "statement"),
    [
        ("dispatcher", "SELECT 1 FROM document_version"),
        ("dispatcher", "SELECT 1 FROM document_block"),
        ("dispatcher", "SELECT 1 FROM graph_edge"),
        ("dispatcher", "UPDATE outbox_event SET payload_json = '{}'"),
        ("dispatcher", "DELETE FROM outbox_event"),
        ("dispatcher", "UPDATE ingestion_run SET document_id = 'doc_other'"),
        ("dispatcher", "DELETE FROM ingestion_run"),
        ("app", "SELECT 1 FROM ingestion_run"),
        ("app", "SELECT 1 FROM outbox_event"),
        ("app", "UPDATE outbox_event SET published_at = now()"),
    ],
)
def test_each_login_can_do_only_its_own_work(
    postgres: PostgresDatabase, login: str, statement: str
) -> None:
    engine: Engine = getattr(postgres, login)
    with (
        pytest.raises(ProgrammingError, match="permission denied"),
        engine.begin() as connection,
    ):
        connection.execute(text(statement))
