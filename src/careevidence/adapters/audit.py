"""Append-only access audit in SQL. The application login may insert and nothing else."""

from __future__ import annotations

from dataclasses import asdict

from sqlalchemy import Engine, insert

from careevidence.adapters.db import audit_event_table
from careevidence.adapters.db_errors import database_errors
from careevidence.domain.audit import AuditEvent


class SqlAuditLog:
    """Implements ``AuditLogPort``. Each event is committed before ``record`` returns."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def record(self, event: AuditEvent) -> None:
        with database_errors(), self._engine.begin() as connection:
            connection.execute(insert(audit_event_table).values(asdict(event)))
