"""Alembic migration upgrade/downgrade verification on an empty test database."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


@pytest.mark.unit
def test_alembic_upgrade_downgrade_roundtrip(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    db_file = tmp_path / "h0_migration_test.sqlite3"
    db_url = f"sqlite+pysqlite:///{db_file}"

    alembic_cfg = Config(str(repo_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(repo_root / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(alembic_cfg, "head")
    engine = create_engine(db_url, future=True)
    expected_tables = {"tenant", "case", "case_run", "outbox_event", "audit_event"}
    tables_after_up = set(inspect(engine).get_table_names())
    assert expected_tables.issubset(tables_after_up)

    command.downgrade(alembic_cfg, "base")
    tables_after_down = set(inspect(engine).get_table_names())
    assert expected_tables.isdisjoint(tables_after_down)

    command.upgrade(alembic_cfg, "head")
    tables_after_reup = set(inspect(engine).get_table_names())
    assert expected_tables.issubset(tables_after_reup)
    engine.dispose()
