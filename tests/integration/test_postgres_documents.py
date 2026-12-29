"""The document repository contract on real PostgreSQL, with the application login.

Run it with ``uv run poe postgres-up`` and ``uv run poe test-postgres``.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress

import pytest
from sqlalchemy import Engine, text

from careevidence.adapters.db import UnsafeDatabaseRoleError
from careevidence.adapters.documents import SqlDocumentRepository, open_document_repository
from careevidence.domain.documents import DocumentState, DocumentVersion
from careevidence.domain.errors import UpstreamUnavailableError, ValidationError
from careevidence.domain.fhir import FhirScope
from tests.contract.document_repository_contract import (
    NOW,
    DocumentRepositoryContract,
    FixedClock,
    events_of,
    make_parsed,
    make_version,
    new_scope,
)
from tests.integration.conftest import PostgresDatabase

pytestmark = pytest.mark.integration

UNEMBEDDED = DocumentState.UNEMBEDDED


def _open(engine: Engine) -> SqlDocumentRepository:
    return open_document_repository(engine.url.render_as_string(hide_password=False), FixedClock())


class TestPostgresRepository(DocumentRepositoryContract):
    @pytest.fixture
    def raw(self, postgres: PostgresDatabase) -> Engine:
        return postgres.admin

    @pytest.fixture
    def repository(self, postgres: PostgresDatabase) -> SqlDocumentRepository:
        return SqlDocumentRepository(postgres.app, FixedClock())

    def test_parallel_writers_store_one_version_and_one_event(
        self, repository: SqlDocumentRepository, raw: Engine
    ) -> None:
        for _ in range(5):
            scope = new_scope()
            version = make_version(scope)
            with ThreadPoolExecutor(8) as pool:
                list(pool.map(lambda _, s=scope, v=version: repository.add_version(s, v), range(8)))
            assert len(events_of(raw, version.document_id)) == 1

    def test_parallel_versions_of_one_document_get_consecutive_numbers(
        self, repository: SqlDocumentRepository, raw: Engine
    ) -> None:
        scope = new_scope()
        first = make_version(scope)
        versions = [
            make_version(scope, str(i), document_id=first.document_id, version_id=f"v{i}")
            for i in range(8)
        ]
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda version: repository.add_version(scope, version), versions))
        numbers = [event["projection_version"] for event in events_of(raw, first.document_id)]
        assert numbers == list(range(1, 9))

    def test_parallel_repeats_of_a_change_count_once(
        self, repository: SqlDocumentRepository, raw: Engine
    ) -> None:
        scope, parsed = new_scope(), make_parsed()
        version = make_version(scope)
        key = (scope, version.document_id, "v1")
        repository.add_version(scope, version)
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda _: repository.save_parsed(*key, parsed), range(8)))
            list(pool.map(lambda _: repository.set_state(*key, UNEMBEDDED), range(8)))
        kinds = [event["event_type"] for event in events_of(raw, version.document_id)]
        assert kinds == ["document.version_added", "document.parsed", "document.state_changed"]

    def test_a_tombstone_and_new_versions_at_once_never_overlap(
        self, repository: SqlDocumentRepository, raw: Engine
    ) -> None:
        """Whoever gets the lock first wins, and nothing is stored after the tombstone."""
        for _ in range(5):
            scope = new_scope()
            first = make_version(scope)
            document_id = first.document_id
            repository.add_version(scope, first)
            versions = [
                make_version(scope, str(i), document_id=document_id, version_id=f"v{i}")
                for i in range(2, 9)
            ]

            def add(version: DocumentVersion, scope: FhirScope = scope) -> None:
                with suppress(ValidationError):
                    repository.add_version(scope, version)

            with ThreadPoolExecutor(8) as pool:
                added = [pool.submit(add, version) for version in versions]
                removed = pool.submit(repository.tombstone, scope, document_id, NOW)
                for future in (*added, removed):
                    future.result()
            kinds = [event["event_type"] for event in events_of(raw, document_id)]
            assert kinds[-1] == "document.tombstoned"
            assert kinds.count("document.tombstoned") == 1
            assert len(repository.list_versions(scope, document_id)) == len(kinds) - 1


def test_only_the_restricted_login_can_open_the_repository(postgres: PostgresDatabase) -> None:
    _open(postgres.app)
    for engine in (postgres.admin, postgres.owner):
        with pytest.raises(UnsafeDatabaseRoleError):
            _open(engine)


@pytest.mark.parametrize("danger", ["member_of_owner", "bypassrls"])
def test_a_login_that_could_become_unsafe_is_refused(
    postgres: PostgresDatabase, danger: str
) -> None:
    app, owner = postgres.app.url.username, postgres.owner.url.username
    grant, revoke = {
        "member_of_owner": (f"GRANT {owner} TO {app}", f"REVOKE {owner} FROM {app}"),
        "bypassrls": (f"ALTER ROLE {app} BYPASSRLS", f"ALTER ROLE {app} NOBYPASSRLS"),
    }[danger]
    with postgres.admin.begin() as connection:
        connection.execute(text(grant))
    try:
        with pytest.raises(UnsafeDatabaseRoleError):
            _open(postgres.app)
    finally:
        with postgres.admin.begin() as connection:
            connection.execute(text(revoke))
    _open(postgres.app)


def test_values_out_of_range_and_an_unreachable_server_are_domain_errors(
    postgres: PostgresDatabase,
) -> None:
    scope = new_scope()
    with pytest.raises(ValidationError):
        _open(postgres.app).add_version(scope, make_version(scope, size_bytes=2**63))
    with pytest.raises(UpstreamUnavailableError):
        open_document_repository("postgresql+psycopg://nobody@127.0.0.1:1/none", FixedClock())
