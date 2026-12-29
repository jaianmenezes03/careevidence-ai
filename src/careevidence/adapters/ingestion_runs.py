"""Ingestion runs and their outbox events in SQL, for the dispatcher login only."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from sqlalchemy import Engine, insert, select, tuple_, update

from careevidence.adapters.db import (
    build_engine,
    ingestion_run_table,
    outbox_event_table,
    require_restricted_role,
)
from careevidence.adapters.db_errors import StoredConflictError, database_errors
from careevidence.domain.errors import UpstreamDataError, ValidationError
from careevidence.domain.events import SCHEMA_VERSION, DocumentEventType
from careevidence.domain.ingestion_runs import (
    IngestionRequest,
    IngestionRunStatus,
    PendingIngestion,
)
from careevidence.domain.ports import ClockPort

_ACTIVE = (IngestionRunStatus.REQUESTED.value, IngestionRunStatus.RUNNING.value)


def open_ingestion_run_store(database_url: str, clock: ClockPort) -> SqlIngestionRunStore:
    """Open the store with the dispatcher login, refused when it could bypass RLS."""
    engine = build_engine(database_url)
    try:
        with database_errors():
            require_restricted_role(engine)
    except Exception:
        engine.dispose()
        raise
    return SqlIngestionRunStore(engine, clock)


class SqlIngestionRunStore:
    """Implements ``IngestionRunStore``. Each method is one short transaction."""

    def __init__(self, engine: Engine, clock: ClockPort) -> None:
        self._engine = engine
        self._clock = clock

    def pending(self, after: PendingIngestion | None, limit: int) -> list[PendingIngestion]:
        table = outbox_event_table
        query = (
            select(table)
            .where(
                table.c.published_at.is_(None),
                table.c.event_type == DocumentEventType.VERSION_ADDED.value,
            )
            .order_by(table.c.created_at, table.c.event_id)
            .limit(limit)
        )
        if after is not None:
            position = tuple_(table.c.created_at, table.c.event_id)
            query = query.where(position > (after.created_at, after.event_id))
        with database_errors(), self._engine.connect() as connection:
            rows = connection.execute(query).mappings().all()
        return [PendingIngestion(r["event_id"], r["created_at"], _request(r)) for r in rows]

    def claim(self, request: IngestionRequest) -> IngestionRunStatus | None:
        row = {
            "run_id": request.run_id,
            "event_id": request.event_id,
            "tenant_id": request.tenant_id,
            "document_id": request.document_id,
            "version_id": request.version_id,
            "status": IngestionRunStatus.REQUESTED.value,
            "created_at": self._clock.now_utc(),
        }
        try:
            with database_errors(), self._engine.begin() as connection:
                connection.execute(insert(ingestion_run_table).values(row))
        except StoredConflictError:
            # The run already exists, or another run of the same version is active.
            return self._status(request.run_id)
        return IngestionRunStatus.REQUESTED

    def mark_accepted(self, request: IngestionRequest) -> None:
        run, outbox = ingestion_run_table, outbox_event_table
        with database_errors(), self._engine.begin() as connection:
            connection.execute(
                update(run)
                .where(
                    run.c.run_id == request.run_id,
                    run.c.status == IngestionRunStatus.REQUESTED.value,
                )
                .values(status=IngestionRunStatus.RUNNING.value)
            )
            connection.execute(
                update(outbox)
                .where(outbox.c.event_id == request.event_id, outbox.c.published_at.is_(None))
                .values(published_at=self._clock.now_utc())
            )

    def active(self, after_run_id: str, limit: int) -> list[IngestionRequest]:
        run, outbox = ingestion_run_table, outbox_event_table
        query = (
            select(outbox)
            .join(run, run.c.event_id == outbox.c.event_id)
            .where(run.c.status.in_(_ACTIVE), run.c.run_id > after_run_id)
            .order_by(run.c.run_id)
            .limit(limit)
        )
        with database_errors(), self._engine.connect() as connection:
            requests = [_request(row) for row in connection.execute(query).mappings()]
        # A run is only created from an event that could be read.
        if None in requests:
            raise UpstreamDataError
        return [request for request in requests if request is not None]

    def finish(self, run_id: str, status: IngestionRunStatus) -> None:
        if not status.is_final:
            raise ValidationError("A run can only finish with a final state.")
        run = ingestion_run_table
        with database_errors(), self._engine.begin() as connection:
            connection.execute(
                update(run)
                .where(run.c.run_id == run_id, run.c.status.in_(_ACTIVE))
                .values(status=status.value, finished_at=self._clock.now_utc())
            )

    def _status(self, run_id: str) -> IngestionRunStatus | None:
        run = ingestion_run_table
        with database_errors(), self._engine.connect() as connection:
            status = connection.execute(
                select(run.c.status).where(run.c.run_id == run_id)
            ).scalar_one_or_none()
        return None if status is None else IngestionRunStatus(status)


def _request(row: Mapping[Any, Any]) -> IngestionRequest | None:
    """Rebuild the request, or nothing when the event does not have the expected shape."""
    if row["schema_version"] != SCHEMA_VERSION:
        return None
    try:
        payload = json.loads(row["payload_json"])
        return IngestionRequest(
            event_id=row["event_id"],
            tenant_id=row["tenant_id"],
            patient_id=payload["patient_id"],
            document_id=payload["document_id"],
            version_id=payload["version_id"],
            content_sha256=payload["content_sha256"],
        )
    except (ValueError, KeyError, TypeError, ValidationError):
        return None
