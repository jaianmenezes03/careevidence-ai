"""The outbox as the projection backends see it, for the dispatcher login only."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from sqlalchemy import ColumnElement, Engine, and_, exists, func, insert, select, tuple_

from careevidence.adapters.db import outbox_event_table, projection_receipt_table
from careevidence.adapters.db_errors import StoredConflictError, database_errors
from careevidence.domain.errors import UpstreamDataError, ValidationError
from careevidence.domain.events import SCHEMA_VERSION, DocumentEventType
from careevidence.domain.ports import ClockPort
from careevidence.domain.projections import DocumentKey, PendingProjection, ProjectionLag

_EVENT_TYPES = [kind.value for kind in DocumentEventType]


class SqlProjectionEventSource:
    """Implements ``ProjectionEventSource``.

    A receipt for each backend and event is used instead of a position in the outbox: an event
    can be committed after another one with a later time, and a position would jump over it.
    ``published_at`` is not used, because it belongs to the workflows (ADR-027).
    """

    def __init__(self, engine: Engine, clock: ClockPort) -> None:
        self._engine = engine
        self._clock = clock

    def pending(
        self, backend: str, after: PendingProjection | None, limit: int
    ) -> list[PendingProjection]:
        table = outbox_event_table
        query = (
            select(table)
            .where(_unapplied(backend))
            .order_by(table.c.created_at, table.c.event_id)
            .limit(limit)
        )
        if after is not None:
            position = tuple_(table.c.created_at, table.c.event_id)
            query = query.where(position > (after.created_at, after.event_id))
        with database_errors(), self._engine.connect() as connection:
            rows = connection.execute(query).mappings().all()
        return [
            PendingProjection(r["event_id"], r["created_at"], r["projection_version"], _key(r))
            for r in rows
        ]

    def acknowledge(self, backend: str, event_id: str) -> None:
        receipt = projection_receipt_table
        row = {"backend": backend, "event_id": event_id, "applied_at": self._clock.now_utc()}
        try:
            with database_errors(), self._engine.begin() as connection:
                connection.execute(insert(receipt).values(row))
        except StoredConflictError:
            query = select(receipt.c.event_id).where(
                receipt.c.backend == backend, receipt.c.event_id == event_id
            )
            with database_errors(), self._engine.connect() as connection:
                if connection.execute(query).one_or_none() is None:
                    raise

    def lag(self, backend: str) -> ProjectionLag:
        table = outbox_event_table
        query = select(
            func.count().label("events"), func.min(table.c.created_at).label("oldest")
        ).where(_unapplied(backend))
        with database_errors(), self._engine.connect() as connection:
            row = connection.execute(query).one()
        return ProjectionLag(row.events, row.oldest)

    def documents(self, after: DocumentKey | None, limit: int) -> list[DocumentKey]:
        table = outbox_event_table
        # The first event of a document is always number 1, and there is only one of it.
        query = (
            select(table)
            .where(table.c.event_type.in_(_EVENT_TYPES), table.c.projection_version == 1)
            .order_by(table.c.tenant_id, table.c.aggregate_id)
            .limit(limit)
        )
        if after is not None:
            position = tuple_(table.c.tenant_id, table.c.aggregate_id)
            query = query.where(position > (after.tenant_id, after.document_id))
        with database_errors(), self._engine.connect() as connection:
            keys = [_key(row) for row in connection.execute(query).mappings()]
        # A document that cannot be read must not be left out of a rebuild in silence.
        if None in keys:
            raise UpstreamDataError
        return [key for key in keys if key is not None]


def _unapplied(backend: str) -> ColumnElement[bool]:
    table, receipt = outbox_event_table, projection_receipt_table
    return and_(
        table.c.event_type.in_(_EVENT_TYPES),
        table.c.projection_version.is_not(None),
        ~exists().where(receipt.c.backend == backend, receipt.c.event_id == table.c.event_id),
    )


def _key(row: Mapping[Any, Any]) -> DocumentKey | None:
    """Return the document of an event, or nothing when it does not have the expected shape."""
    if row["schema_version"] != SCHEMA_VERSION:
        return None
    try:
        payload = json.loads(row["payload_json"])
        key = DocumentKey(row["tenant_id"], payload["patient_id"], payload["document_id"])
    except (ValueError, KeyError, TypeError, ValidationError):
        return None
    return key if key.document_id == row["aggregate_id"] else None
