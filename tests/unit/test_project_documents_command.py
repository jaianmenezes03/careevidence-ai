"""The command that updates the projection, on SQLite."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import update
from typer.testing import CliRunner

from careevidence.adapters.db import build_engine, document_version_table, metadata
from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.cli.main import app
from tests.contract.document_repository_contract import (
    SECRET_TEXT,
    FixedClock,
    new_scope,
    seed_tenants,
)
from tests.contract.projection_contract import full_document

pytestmark = pytest.mark.unit


def test_the_command_reports_counts_and_no_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = f"sqlite+pysqlite:///{(tmp_path / 'command.sqlite3').as_posix()}"
    engine = build_engine(url)
    metadata.create_all(engine)
    seed_tenants(engine)
    document_id = full_document(SqlDocumentRepository(engine, FixedClock()), new_scope())
    engine.dispose()
    monkeypatch.setenv("CAREEVIDENCE_DATABASE_URL", url)
    monkeypatch.delenv("CAREEVIDENCE_OUTBOX_DATABASE_URL", raising=False)
    refused = CliRunner().invoke(app, ["project-documents"])
    assert refused.exit_code == 1
    assert "CAREEVIDENCE_OUTBOX_DATABASE_URL" in refused.output

    monkeypatch.setenv("CAREEVIDENCE_OUTBOX_DATABASE_URL", url)
    result = CliRunner().invoke(app, ["project-documents", "--reconcile"])
    assert result.exit_code == 0
    summary = json.loads(result.stdout)
    assert (summary["applied"], summary["checked"], summary["repaired"]) == (1, 1, 0)
    assert (summary["pending_events"], summary["lag_seconds"]) == (0, 0.0)
    assert document_id not in result.output and SECRET_TEXT not in result.output

    # A document that cannot be copied is counted, and the command ends with an error.
    engine = build_engine(url)
    with engine.begin() as connection:
        connection.execute(update(document_version_table).values(media_type=""))
    engine.dispose()
    result = CliRunner().invoke(app, ["project-documents", "--reconcile"])
    assert result.exit_code == 1
    summary = json.loads(result.stdout.splitlines()[-1])
    assert (summary["failed"], summary["checked"], summary["failed_checks"]) == (0, 1, 1)
    assert document_id not in result.output and SECRET_TEXT not in result.output
