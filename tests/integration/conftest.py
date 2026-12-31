"""A migrated PostgreSQL database for one test module. An unreachable server is a failure."""

from __future__ import annotations

import os
import secrets
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import URL, Engine, create_engine, make_url, text

from careevidence.adapters.db import build_engine
from tests.contract.document_repository_contract import seed_tenants

ROOT = Path(__file__).resolve().parents[2]
# Development values from compose.yaml, valid only for the local container.
LOCAL_URL = "postgresql+psycopg://careevidence:careevidence_local_dev_only@127.0.0.1:5432/postgres"


@dataclass(frozen=True)
class PostgresDatabase:
    """The same database seen by four logins."""

    admin: Engine  # superuser: ignores row-level security, only for setup and inspection
    owner: Engine  # ran the migrations and owns the tables
    app: Engine  # member of careevidence_app, like the application
    dispatcher: Engine  # member of careevidence_dispatcher, like the outbox dispatcher


@pytest.fixture(scope="module")
def postgres() -> Iterator[PostgresDatabase]:
    """Create a database and three logins with random names, and remove only those at the end."""
    server_url = make_url(os.environ.get("CAREEVIDENCE_DATABASE_URL", LOCAL_URL))
    suffix, password = secrets.token_hex(6), secrets.token_hex(16)
    name, owner, app = f"test_{suffix}", f"test_owner_{suffix}", f"test_app_{suffix}"
    dispatcher = f"test_dispatcher_{suffix}"
    server = create_engine(server_url, isolation_level="AUTOCOMMIT")
    engines: list[Engine] = []

    def connect(url: URL) -> Engine:
        engines.append(build_engine(url.render_as_string(hide_password=False)))
        return engines[-1]

    with server.connect() as connection:
        connection.execute(
            text(
                "DO $$ BEGIN"
                " IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'careevidence_app')"
                " THEN CREATE ROLE careevidence_app NOLOGIN; END IF;"
                " IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'careevidence_dispatcher')"
                " THEN CREATE ROLE careevidence_dispatcher NOLOGIN; END IF; END $$"
            )
        )
        connection.execute(text(f"CREATE ROLE {owner} LOGIN PASSWORD '{password}'"))
        connection.execute(
            text(f"CREATE ROLE {app} LOGIN PASSWORD '{password}' IN ROLE careevidence_app")
        )
        connection.execute(
            text(
                f"CREATE ROLE {dispatcher} LOGIN PASSWORD '{password}'"
                " IN ROLE careevidence_dispatcher"
            )
        )
        connection.execute(text(f"CREATE DATABASE {name} OWNER {owner}"))
    try:
        admin = connect(server_url.set(database=name))
        with admin.begin() as connection:  # the owner of the tables is no superuser
            connection.execute(text("CREATE EXTENSION vector"))
        owner_url = server_url.set(database=name, username=owner, password=password)
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "migrations"))
        config.set_main_option("sqlalchemy.url", owner_url.render_as_string(hide_password=False))
        command.upgrade(config, "head")
        command.check(config)
        database = PostgresDatabase(
            admin=admin,
            owner=connect(owner_url),
            app=connect(owner_url.set(username=app)),
            dispatcher=connect(owner_url.set(username=dispatcher)),
        )
        seed_tenants(database.owner)
        yield database
    finally:
        for engine in engines:
            engine.dispose()
        with server.connect() as connection:
            connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
            connection.execute(text(f"DROP ROLE {app}"))
            connection.execute(text(f"DROP ROLE {dispatcher}"))
            connection.execute(text(f"DROP ROLE {owner}"))
        server.dispose()
