"""Offline document repository tests: the shared contract on SQLite plus database failures."""

from __future__ import annotations

import traceback
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from careevidence.adapters.db import build_engine, metadata
from careevidence.adapters.documents import SqlDocumentRepository, open_document_repository
from careevidence.domain.errors import NotFoundError, UpstreamUnavailableError
from tests.contract.document_repository_contract import (
    SECRET_TEXT,
    DocumentRepositoryContract,
    FixedClock,
    make_parsed,
    make_version,
    new_scope,
    seed_tenants,
)

pytestmark = pytest.mark.contract


class TestSqliteRepository(DocumentRepositoryContract):
    @pytest.fixture
    def raw(self, tmp_path: Path) -> Iterator[Engine]:
        engine = build_engine(f"sqlite+pysqlite:///{tmp_path / 'documents.sqlite3'}")
        metadata.create_all(engine)
        seed_tenants(engine)
        yield engine
        engine.dispose()

    @pytest.fixture
    def repository(self, raw: Engine) -> SqlDocumentRepository:
        return open_document_repository(raw.url.render_as_string(hide_password=False), FixedClock())

    def test_database_errors_carry_no_document_text(
        self, repository: SqlDocumentRepository, raw: Engine
    ) -> None:
        scope = new_scope()
        version = make_version(scope)
        repository.add_version(scope, version)
        with raw.begin() as connection:
            connection.execute(text("DROP TABLE document_block"))
        with pytest.raises(UpstreamUnavailableError) as caught:
            repository.save_parsed(scope, version.document_id, "v1", make_parsed())
        printed = "".join(traceback.format_exception(caught.value))
        assert SECRET_TEXT not in printed
        assert SECRET_TEXT not in str(caught.value.__context__)

    def test_unknown_tenant_is_refused(self, repository: SqlDocumentRepository) -> None:
        scope = new_scope("tenant_unknown")
        with pytest.raises(NotFoundError):
            repository.add_version(scope, make_version(scope))
