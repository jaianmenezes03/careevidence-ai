"""Append-only access audit in SQL. The application adds events and reads one run at a time."""

from __future__ import annotations

from dataclasses import asdict

from sqlalchemy import Engine, insert, select, text, tuple_

from careevidence.adapters.db import audit_event_table
from careevidence.adapters.db_errors import database_errors
from careevidence.domain.audit import (
    AuditAction,
    AuditEvent,
    AuditFilter,
    AuditOutcome,
    AuditPosition,
)

# Row-level security shows nothing without both. They end with the transaction.
_SET_RUN = text(
    "SELECT set_config('careevidence.tenant_id', :tenant_id, true),"
    " set_config('careevidence.run_id', :run_id, true)"
)


class SqlAuditLog:
    """Implements ``AuditLogPort``. Each event is committed before ``record`` returns."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def record(self, event: AuditEvent) -> None:
        with database_errors(), self._engine.begin() as connection:
            connection.execute(insert(audit_event_table).values(asdict(event)))


class SqlAuditTrail:
    """Implements ``AuditTrailPort``. The query has the same limits as the policy."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def list_run(
        self,
        tenant_id: str,
        run_id: str,
        chosen: AuditFilter,
        after: AuditPosition | None,
        limit: int,
    ) -> tuple[AuditEvent, ...]:
        table = audit_event_table
        query = (
            select(table)
            .where(table.c.tenant_id == tenant_id, table.c.run_id == run_id)
            .order_by(table.c.created_at.desc(), table.c.audit_id.desc())
            .limit(limit)
        )
        if chosen.action is not None:
            query = query.where(table.c.action == chosen.action)
        if chosen.outcome is not None:
            query = query.where(table.c.outcome == chosen.outcome.value)
        if after is not None:
            query = query.where(
                tuple_(table.c.created_at, table.c.audit_id) < (after.at, after.audit_id)
            )
        with database_errors(), self._engine.begin() as connection:
            if connection.dialect.name == "postgresql":
                connection.execute(_SET_RUN, {"tenant_id": tenant_id, "run_id": run_id})
            rows = connection.execute(query).mappings().all()
        return tuple(
            AuditEvent(
                **{
                    **row,
                    "action": AuditAction(row["action"]),
                    "outcome": AuditOutcome(row["outcome"]),
                }
            )
            for row in rows
        )
