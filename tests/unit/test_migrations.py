"""Alembic migration upgrade/downgrade verification on an empty test database."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from careevidence.adapters.db import PATIENT_TABLES


@pytest.mark.unit
def test_alembic_upgrade_downgrade_roundtrip(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    db_file = tmp_path / "h0_migration_test.sqlite3"
    db_url = f"sqlite+pysqlite:///{db_file}"

    alembic_cfg = Config(str(repo_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(repo_root / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(alembic_cfg, "head")
    command.check(alembic_cfg)  # the tables in code match the migrations
    engine = create_engine(db_url, future=True)
    expected_tables = {"tenant", "case", "case_run", "outbox_event", "audit_event"}
    expected_tables |= {table.name for table in PATIENT_TABLES}
    tables_after_up = set(inspect(engine).get_table_names())
    assert expected_tables.issubset(tables_after_up)

    command.downgrade(alembic_cfg, "base")
    tables_after_down = set(inspect(engine).get_table_names())
    assert expected_tables.isdisjoint(tables_after_down)

    command.upgrade(alembic_cfg, "head")
    tables_after_reup = set(inspect(engine).get_table_names())
    assert expected_tables.issubset(tables_after_reup)
    engine.dispose()


@pytest.mark.unit
def test_h2_migration_keeps_existing_outbox_events(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    db_url = f"sqlite+pysqlite:///{tmp_path / 'outbox.sqlite3'}"
    alembic_cfg = Config(str(repo_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(repo_root / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)
    engine = create_engine(db_url)

    command.upgrade(alembic_cfg, "0001_h0_foundation")
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO tenant VALUES ('t1', 'T1', '2026-01-01')"))
        for event_id in ("e1", "e2"):
            connection.execute(
                text(
                    "INSERT INTO outbox_event (event_id, tenant_id, aggregate_id, event_type,"
                    " payload_json, created_at)"
                    " VALUES (:event_id, 't1', 'run_1', 'run.queued', '{}', '2026-01-01')"
                ),
                {"event_id": event_id},
            )
    command.upgrade(alembic_cfg, "head")
    query = text("SELECT event_id, schema_version, projection_version FROM outbox_event")
    with engine.connect() as connection:
        assert {tuple(row) for row in connection.execute(query)} == {
            ("e1", 1, None),
            ("e2", 1, None),
        }
    command.downgrade(alembic_cfg, "0001_h0_foundation")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM outbox_event")).scalar_one() == 2
    engine.dispose()


@pytest.mark.unit
def test_migrations_prefer_their_own_login(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    alembic_cfg = Config(str(repo_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(repo_root / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", "")
    urls = {name: f"sqlite+pysqlite:///{tmp_path / name}.sqlite3" for name in ("app", "owner")}
    monkeypatch.setenv("CAREEVIDENCE_DATABASE_URL", urls["app"])
    monkeypatch.setenv("CAREEVIDENCE_MIGRATION_DATABASE_URL", urls["owner"])
    command.upgrade(alembic_cfg, "head")
    assert (tmp_path / "owner.sqlite3").exists()
    assert not (tmp_path / "app.sqlite3").exists()


@pytest.mark.unit
def test_tombstone_migration_keeps_documents_and_older_failures(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    db_url = f"sqlite+pysqlite:///{tmp_path / 'documents.sqlite3'}"
    alembic_cfg = Config(str(repo_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(repo_root / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)
    engine = create_engine(db_url)

    command.upgrade(alembic_cfg, "0004_case_graph")
    with engine.begin() as connection:
        for statement in (
            "INSERT INTO tenant VALUES ('t1', 'T1', '2026-01-01')",
            "INSERT INTO document (tenant_id, document_id, patient_id, projection_version,"
            " created_at) VALUES ('t1', 'd1', 'p1', 2, '2026-01-01')",
            "INSERT INTO document_version (tenant_id, document_id, version_id, patient_id,"
            " content_sha256, media_type, size_bytes, recorded_at, state, created_at)"
            " VALUES ('t1', 'd1', 'v1', 'p1', 'x', 'y', 1, '2026-01-01', 'FAILED', '2026-01-01')",
        ):
            connection.execute(text(statement))
    command.upgrade(alembic_cfg, "head")
    query = text(
        "SELECT state, failure_reason, tombstoned_at"
        " FROM document_version JOIN document USING (tenant_id, document_id)"
    )
    with engine.connect() as connection:
        assert [tuple(row) for row in connection.execute(query)] == [("FAILED", None, None)]
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text("UPDATE document_version SET state = 'INCOMPLETE', failure_reason = 'script'")
        )
    command.downgrade(alembic_cfg, "0004_case_graph")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT state FROM document_version")).scalar() == "FAILED"
    engine.dispose()


@pytest.mark.unit
def test_audit_run_migration_keeps_older_events(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    db_url = f"sqlite+pysqlite:///{tmp_path / 'audit.sqlite3'}"
    alembic_cfg = Config(str(repo_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(repo_root / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)
    engine = create_engine(db_url)

    command.upgrade(alembic_cfg, "0007_projections")
    with engine.begin() as connection:
        for statement in (
            "INSERT INTO tenant VALUES ('t1', 'T1', '2026-01-01')",
            "INSERT INTO audit_event (audit_id, tenant_id, actor_id, action, resource_ref, outcome,"
            " correlation_id, created_at)"
            " VALUES ('a1', 't1', 'u1', 'evidence.read', 'ev_1', 'allowed', 'r1', '2026-01-01')",
        ):
            connection.execute(text(statement))
    command.upgrade(alembic_cfg, "head")
    with engine.connect() as connection:
        rows = connection.execute(text("SELECT audit_id, run_id FROM audit_event")).all()
    assert [tuple(row) for row in rows] == [("a1", None)]
    command.downgrade(alembic_cfg, "0007_projections")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT audit_id FROM audit_event")).scalar() == "a1"
    engine.dispose()
