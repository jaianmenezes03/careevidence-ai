"""The projection on real PostgreSQL, with the application and the dispatcher login.

Run it with ``uv run poe postgres-up`` and ``uv run poe test-postgres``.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import ProgrammingError

from careevidence.adapters.config import Settings
from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.adapters.projections.events import SqlProjectionEventSource
from careevidence.adapters.projections.postgres import SqlProjectionStore
from careevidence.application.projections import project_document
from careevidence.cli.projections import project_stored_documents
from tests.contract.document_repository_contract import NOW, FixedClock, new_scope
from tests.contract.projection_contract import (
    ProjectionEventContract,
    ProjectionStoreContract,
    entity,
    full_document,
)
from tests.integration.conftest import PostgresDatabase

pytestmark = pytest.mark.integration


@pytest.fixture
def documents(postgres: PostgresDatabase) -> SqlDocumentRepository:
    return SqlDocumentRepository(postgres.app, FixedClock())


@pytest.fixture
def events(postgres: PostgresDatabase) -> SqlProjectionEventSource:
    return SqlProjectionEventSource(postgres.dispatcher, FixedClock())


@pytest.fixture
def store(postgres: PostgresDatabase) -> SqlProjectionStore:
    return SqlProjectionStore(postgres.app)


class TestPostgres(ProjectionStoreContract, ProjectionEventContract):
    """The shared contract with row-level security and the grants of the migration."""


def test_parallel_writers_leave_the_newest_version_whole(store: SqlProjectionStore) -> None:
    for _ in range(5):
        scope = new_scope()
        versions = [entity("e", number, *[f"v{number}"] * 5) for number in range(1, 9)]
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda given, s=scope: store.apply(s, given), versions))
        assert store.get(scope, "e") == versions[-1]


def test_the_command_ends_without_lag_and_repeats_without_work(
    postgres: PostgresDatabase, documents: SqlDocumentRepository, store: SqlProjectionStore
) -> None:
    scopes = [new_scope("tenant_alpha"), new_scope("tenant_beta")]
    kept = [full_document(documents, scope) for scope in scopes]
    withdrawn = full_document(documents, scopes[0])
    documents.tombstone(scopes[0], withdrawn, NOW)

    def url(engine: Engine) -> str:
        return engine.url.render_as_string(hide_password=False)

    settings = Settings(
        database_url=url(postgres.app), outbox_database_url=url(postgres.dispatcher)
    )
    first = project_stored_documents(settings, reconcile=True)
    assert first["applied"] >= 3
    assert (first["repaired"], first["pending_events"], first["lag_seconds"]) == (0, 0, 0.0)
    for scope, document_id in zip(scopes, kept, strict=True):
        expected = project_document(documents.read_snapshot(scope, document_id))
        assert store.get(scope, document_id) == expected
    gone = store.get(scopes[0], withdrawn)
    assert gone is not None and gone.tombstoned and gone.records == ()
    second = project_stored_documents(settings, reconcile=True)
    assert (second["applied"], second["current"], second["repaired"]) == (0, 0, 0)


@pytest.mark.parametrize(
    ("login", "statement"),
    [
        ("dispatcher", "SELECT 1 FROM projection_entity"),
        ("dispatcher", "SELECT 1 FROM projection_record"),
        ("dispatcher", "DELETE FROM projection_receipt"),
        ("dispatcher", "UPDATE projection_receipt SET applied_at = now()"),
        ("app", "SELECT 1 FROM projection_receipt"),
        ("app", "DELETE FROM projection_entity"),
        ("app", "UPDATE projection_record SET body = '{}'"),
    ],
)
def test_each_login_has_only_its_part(
    postgres: PostgresDatabase, login: str, statement: str
) -> None:
    engine: Engine = getattr(postgres, login)
    with (
        pytest.raises(ProgrammingError, match="permission denied"),
        engine.begin() as connection,
    ):
        connection.execute(text(statement))
