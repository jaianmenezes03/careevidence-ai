#!/usr/bin/env python3
"""PostgreSQL integration gate: Alembic roundtrip, table creation, tenant isolation.

Runs against the database in CAREEVIDENCE_DATABASE_URL (PostgreSQL required):

1. alembic upgrade head, and assert every table exists;
2. alembic downgrade base, and assert every table is gone;
3. alembic upgrade head again, and assert the tables are recreated;
4. insert two synthetic tenants with cases and assert that filtering by
   tenant_id returns only that tenant's rows (basic tenant query isolation).

Requires a PostgreSQL driver (psycopg). Exit codes: 0 on success, 1 on failure.
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine

REPO_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_TABLES: frozenset[str] = frozenset(
    {
        "tenant",
        "case",
        "case_run",
        "outbox_event",
        "audit_event",
        "document",
        "document_version",
        "document_block",
        "document_chunk",
        "evidence_reference",
        "ingestion_run",
        "case_graph",
        "graph_edge",
        "projection_entity",
        "projection_record",
        "projection_receipt",
        "search_index",
        "search_patient_chunk",
        "search_policy_chunk",
        "cost_budget",
        "cost_entry",
    }
)


class IntegrationFailureError(Exception):
    """Raised when an integration assertion fails."""


def alembic_config(database_url: str) -> Config:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(REPO_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return config


def table_names(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def assert_tables_present(engine: Engine, stage: str) -> None:
    present = table_names(engine)
    missing = EXPECTED_TABLES - present
    if missing:
        raise IntegrationFailureError(
            f"{stage}: missing tables {sorted(missing)} (found {sorted(present)})"
        )
    print(f"{stage}: tables present {sorted(EXPECTED_TABLES)}")


def assert_tables_absent(engine: Engine, stage: str) -> None:
    remaining = EXPECTED_TABLES & table_names(engine)
    if remaining:
        raise IntegrationFailureError(f"{stage}: tables still present {sorted(remaining)}")
    print(f"{stage}: tables removed")


def check_tenant_query_isolation(engine: Engine) -> None:
    now = datetime.now(UTC)
    tenants = ("tenant_ci_alpha", "tenant_ci_beta")
    with engine.begin() as connection:
        for tenant in tenants:
            connection.execute(
                text(
                    "INSERT INTO tenant (tenant_id, name, created_at) "
                    "VALUES (:tenant_id, :name, :created_at)"
                ),
                {"tenant_id": tenant, "name": f"CI {tenant}", "created_at": now},
            )
            for index in range(2 if tenant.endswith("alpha") else 1):
                connection.execute(
                    text(
                        'INSERT INTO "case" (case_id, tenant_id, patient_id, '
                        "service_request_ref, policy_family, created_at) "
                        "VALUES (:case_id, :tenant_id, :patient_id, :ref, :family, :created_at)"
                    ),
                    {
                        "case_id": f"case_{tenant}_{index}",
                        "tenant_id": tenant,
                        "patient_id": f"patient_syn_{tenant}_{index}",
                        "ref": f"ServiceRequest/syn-{index}",
                        "family": "fictional-policy-referral",
                        "created_at": now,
                    },
                )

    try:
        with engine.connect() as connection:
            for tenant in tenants:
                rows = connection.execute(
                    text('SELECT tenant_id FROM "case" WHERE tenant_id = :tenant_id'),
                    {"tenant_id": tenant},
                ).all()
                expected = 2 if tenant.endswith("alpha") else 1
                if len(rows) != expected or any(row[0] != tenant for row in rows):
                    raise IntegrationFailureError(
                        f"tenant query isolation failed for {tenant}: got {rows!r}"
                    )
                print(f"tenant query isolation: {tenant} sees {len(rows)} own case(s), 0 foreign")
            unknown: int = connection.execute(
                text('SELECT COUNT(*) FROM "case" WHERE tenant_id = :tenant_id'),
                {"tenant_id": "tenant_ci_unknown"},
            ).scalar_one()
            if unknown != 0:
                raise IntegrationFailureError(f"unknown tenant unexpectedly sees {unknown} case(s)")
            print("tenant query isolation: unknown tenant sees 0 cases")
    finally:
        with engine.begin() as connection:
            connection.execute(
                text('DELETE FROM "case" WHERE tenant_id IN (:a, :b)'),
                {"a": tenants[0], "b": tenants[1]},
            )
            connection.execute(
                text("DELETE FROM tenant WHERE tenant_id IN (:a, :b)"),
                {"a": tenants[0], "b": tenants[1]},
            )


def main() -> int:
    database_url = os.environ.get("CAREEVIDENCE_DATABASE_URL", "")
    if not database_url.startswith("postgresql"):
        print(
            "postgres integration: CAREEVIDENCE_DATABASE_URL must be a postgresql URL",
            file=sys.stderr,
        )
        return 1

    config = alembic_config(database_url)
    engine = create_engine(database_url, future=True)
    try:
        if engine.dialect.name != "postgresql":
            raise IntegrationFailureError(f"expected PostgreSQL, got {engine.dialect.name}")
        with engine.connect() as connection:
            version: str = connection.execute(text("SHOW server_version")).scalar_one()
        print(f"connected to PostgreSQL server_version={version}")

        command.upgrade(config, "head")
        assert_tables_present(engine, "upgrade head")

        command.downgrade(config, "base")
        assert_tables_absent(engine, "downgrade base")

        command.upgrade(config, "head")
        assert_tables_present(engine, "upgrade head (again)")

        check_tenant_query_isolation(engine)
    except IntegrationFailureError as exc:
        print(f"postgres integration: FAIL: {exc}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()

    print("postgres integration: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
