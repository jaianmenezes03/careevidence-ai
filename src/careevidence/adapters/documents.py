"""Document metadata in SQL. PostgreSQL adds row-level security under the same queries."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from sqlalchemy import (
    ColumnElement,
    Connection,
    Engine,
    Table,
    and_,
    func,
    insert,
    or_,
    select,
    update,
)

from careevidence.adapters.db import (
    build_engine,
    document_block_table,
    document_chunk_table,
    document_table,
    document_version_table,
    evidence_reference_table,
    outbox_event_table,
    require_restricted_role,
    scoped_transaction,
)
from careevidence.adapters.db_errors import StoredConflictError, database_errors
from careevidence.adapters.document_rows import (
    Row,
    RowView,
    block_to_row,
    child_to_row,
    evidence_from_row,
    evidence_to_row,
    pages_to_json,
    parent_to_row,
    parents_from_rows,
    parsed_from_rows,
    require_storable,
    version_from_row,
    version_to_row,
)
from careevidence.domain.documents import (
    CITABLE_STATES,
    DocumentState,
    DocumentSummary,
    DocumentVersion,
    ParentChunk,
    ParsedDocument,
    advance_state,
    version_as_of,
)
from careevidence.domain.errors import (
    NotFoundError,
    QuarantineReason,
    UpstreamDataError,
    ValidationError,
)
from careevidence.domain.events import SCHEMA_VERSION, DocumentEvent, DocumentEventType
from careevidence.domain.evidence import EvidenceRef
from careevidence.domain.fhir import FhirScope
from careevidence.domain.ports import ClockPort
from careevidence.domain.projections import DocumentSnapshot, VersionSnapshot
from careevidence.domain.validation import require, require_aware


def open_document_repository(database_url: str, clock: ClockPort) -> SqlDocumentRepository:
    """Open the repository with the application login."""
    return SqlDocumentRepository(open_document_engine(database_url), clock)


def open_document_engine(database_url: str) -> Engine:
    """Connect with the application login, refused when it could bypass RLS."""
    engine = build_engine(database_url)
    try:
        with database_errors():
            require_restricted_role(engine)
    except Exception:
        engine.dispose()
        raise
    return engine


class SqlDocumentRepository:
    """Implements ``DocumentRepository``. Each method is one transaction for one patient."""

    def __init__(self, engine: Engine, clock: ClockPort) -> None:
        self._engine = engine
        self._clock = clock

    def add_version(self, scope: FhirScope, version: DocumentVersion) -> None:
        _require_owned(scope, version.tenant_id, version.patient_id)
        require_storable([version_to_row(version)])
        try:
            self._insert_version(scope, version)
        except StoredConflictError:
            # Another writer may have just stored it, so look again before calling it a conflict.
            try:
                self._insert_version(scope, version)
            except StoredConflictError:
                self._refuse_version(scope, version)

    def _insert_version(self, scope: FhirScope, version: DocumentVersion) -> None:
        with self._transaction(scope) as connection:
            document = _lock_document(connection, scope, version.document_id)
            stored = _find_version(connection, scope, version.document_id, version.version_id)
            if stored is not None:
                _require_same(version_from_row(stored), version)
                return
            now = self._clock.now_utc()
            if document is None:
                new_document = {
                    "tenant_id": scope.tenant_id,
                    "patient_id": scope.patient_id,
                    "document_id": version.document_id,
                    "projection_version": 0,
                    "created_at": now,
                }
                connection.execute(insert(document_table).values(new_document))
            else:
                require(document["tombstoned_at"] is None, "The document was withdrawn.")
            row = {
                **version_to_row(version),
                "state": DocumentState.INCOMPLETE.value,
                "created_at": now,
            }
            connection.execute(insert(document_version_table).values(row))
            self._publish(connection, scope, DocumentEventType.VERSION_ADDED, row)

    def _refuse_version(self, scope: FhirScope, version: DocumentVersion) -> None:
        """Explain a conflict only when the caller already owns the document."""
        with self._transaction(scope) as connection:
            if _lock_document(connection, scope, version.document_id) is None:
                raise NotFoundError
        raise ValidationError("Document version conflicts with the stored versions.")

    def get_version(self, scope: FhirScope, document_id: str, version_id: str) -> DocumentVersion:
        with self._transaction(scope) as connection:
            return version_from_row(_get_version(connection, scope, document_id, version_id))

    def list_versions(self, scope: FhirScope, document_id: str) -> tuple[DocumentVersion, ...]:
        table = document_version_table
        query = select(table).where(_owned(table, scope, document_id=document_id))
        with self._transaction(scope) as connection:
            rows = connection.execute(query.order_by(table.c.recorded_at, table.c.version_id))
            versions = tuple(version_from_row(row) for row in rows.mappings())
        if not versions:
            raise NotFoundError
        return versions

    def find_same_content(self, scope: FhirScope, version: DocumentVersion) -> tuple[str, ...]:
        _require_owned(scope, version.tenant_id, version.patient_id)
        table = document_version_table
        same = _owned(table, scope, content_sha256=version.content_sha256)
        query = select(table.c.document_id).where(same, table.c.document_id != version.document_id)
        with self._transaction(scope) as connection:
            return tuple(connection.execute(query.order_by(table.c.document_id)).scalars())

    def get_state(self, scope: FhirScope, document_id: str, version_id: str) -> DocumentState:
        with self._transaction(scope) as connection:
            return DocumentState(_get_version(connection, scope, document_id, version_id)["state"])

    def set_state(
        self,
        scope: FhirScope,
        document_id: str,
        version_id: str,
        target: DocumentState,
        reason: QuarantineReason | None = None,
    ) -> None:
        require(
            (reason is not None) == (target is DocumentState.FAILED),
            "A failed state, and only a failed state, needs a reason.",
        )
        with self._transaction(scope) as connection:
            _lock_document(connection, scope, document_id)
            row = _get_version(connection, scope, document_id, version_id)
            current = DocumentState(row["state"])
            if current is target:
                return
            changes = {
                "state": advance_state(current, target).value,
                "failure_reason": None if reason is None else reason.value,
            }
            _update_version(connection, scope, row, changes)
            self._publish(connection, scope, DocumentEventType.STATE_CHANGED, {**row, **changes})

    def get_failure_reason(
        self, scope: FhirScope, document_id: str, version_id: str
    ) -> QuarantineReason | None:
        with self._transaction(scope) as connection:
            stored = _get_version(connection, scope, document_id, version_id)["failure_reason"]
            return None if stored is None else QuarantineReason(stored)

    def list_documents(self, scope: FhirScope) -> tuple[DocumentSummary, ...]:
        document, version = document_table, document_version_table
        key = ("tenant_id", "patient_id", "document_id")
        query = (
            select(
                document.c.document_id,
                func.max(version.c.recorded_at).label("last_recorded_at"),
                document.c.tombstoned_at,
            )
            .join(version, and_(*(version.c[name] == document.c[name] for name in key)))
            .where(_owned(document, scope))
            .group_by(document.c.document_id, document.c.tombstoned_at)
            .order_by(document.c.document_id)
        )
        with self._transaction(scope) as connection:
            return tuple(DocumentSummary(**row) for row in connection.execute(query).mappings())

    def tombstone(self, scope: FhirScope, document_id: str, at: datetime) -> None:
        require_aware(at, "at")
        require(at <= self._clock.now_utc(), "A document cannot be withdrawn in the future.")
        table = document_version_table
        query = select(table).where(_owned(table, scope, document_id=document_id))
        with self._transaction(scope) as connection:
            document = _lock_document(connection, scope, document_id)
            if document is None:
                raise NotFoundError
            if document["tombstoned_at"] is not None:
                return
            rows = {row["version_id"]: row for row in connection.execute(query).mappings()}
            require(
                all(row["recorded_at"] <= at for row in rows.values()),
                "The document has a version newer than that.",
            )
            in_force = version_as_of(map(version_from_row, rows.values()), at, tombstoned_at=None)
            if in_force is None:
                raise UpstreamDataError
            connection.execute(
                update(document_table)
                .where(_owned(document_table, scope, document_id=document_id))
                .values(tombstoned_at=at)
            )
            self._publish(
                connection, scope, DocumentEventType.TOMBSTONED, rows[in_force.version_id]
            )

    def get_tombstone(self, scope: FhirScope, document_id: str) -> datetime | None:
        query = select(document_table.c.tombstoned_at).where(
            _owned(document_table, scope, document_id=document_id)
        )
        with self._transaction(scope) as connection:
            row = connection.execute(query).one_or_none()
        if row is None:
            raise NotFoundError
        tombstoned_at: datetime | None = row.tombstoned_at
        return tombstoned_at

    def save_parsed(
        self, scope: FhirScope, document_id: str, version_id: str, parsed: ParsedDocument
    ) -> None:
        blocks = [block_to_row(block, index) for index, block in enumerate(parsed.blocks)]
        changes = {
            "parser_version": parsed.parser_version,
            "pages_json": pages_to_json(parsed.pages),
        }
        require_storable([changes, *blocks])
        with self._transaction(scope) as connection:
            _lock_document(connection, scope, document_id)
            row = _get_version(connection, scope, document_id, version_id)
            if row["parser_version"] is not None:
                _require_same(_read_parsed(connection, scope, row), parsed)
                return
            _update_version(connection, scope, row, changes)
            _insert_parts(connection, document_block_table, row, blocks)
            self._publish(connection, scope, DocumentEventType.PARSED, row)

    def get_parsed(self, scope: FhirScope, document_id: str, version_id: str) -> ParsedDocument:
        with self._transaction(scope) as connection:
            row = _get_version(connection, scope, document_id, version_id)
            if row["parser_version"] is None:
                raise NotFoundError
            return _read_parsed(connection, scope, row)

    def save_chunks(
        self,
        scope: FhirScope,
        document_id: str,
        version_id: str,
        parents: tuple[ParentChunk, ...],
    ) -> None:
        require(bool(parents), "There are no chunks to save.")
        parent_rows = [parent_to_row(parent, index) for index, parent in enumerate(parents)]
        child_rows = [child_to_row(child) for parent in parents for child in parent.children]
        require_storable([*parent_rows, *child_rows])
        with self._transaction(scope) as connection:
            _lock_document(connection, scope, document_id)
            row = _get_version(connection, scope, document_id, version_id)
            stored = _read_chunks(connection, scope, row)
            if stored:
                _require_same(stored, parents)
                return
            blocks = {block["block_id"] for block in _parts(connection, scope, row)}
            cited = {s.block_id for p in parents for child in p.children for s in child.sources}
            require(cited <= blocks, "A chunk cites a block that is not stored.")
            _insert_parts(connection, document_chunk_table, row, parent_rows)
            _insert_parts(connection, document_chunk_table, row, child_rows)
            self._publish(connection, scope, DocumentEventType.CHUNKED, row)

    def get_chunks(
        self, scope: FhirScope, document_id: str, version_id: str
    ) -> tuple[ParentChunk, ...]:
        with self._transaction(scope) as connection:
            row = _get_version(connection, scope, document_id, version_id)
            return _read_chunks(connection, scope, row)

    def read_snapshot(self, scope: FhirScope, document_id: str) -> DocumentSnapshot:
        """Read a whole document while its writers wait, so the number fits what is returned."""
        table = document_version_table
        query = select(table).where(_owned(table, scope, document_id=document_id))
        with self._transaction(scope) as connection:
            document = _lock_document(connection, scope, document_id)
            if document is None:
                raise NotFoundError
            rows = connection.execute(query.order_by(table.c.recorded_at, table.c.version_id))
            versions = tuple(
                VersionSnapshot(
                    version_from_row(row),
                    DocumentState(row["state"]),
                    _read_chunks(connection, scope, row),
                )
                for row in rows.mappings().all()
            )
            return DocumentSnapshot(
                document_id,
                document["projection_version"],
                document["tombstoned_at"],
                versions,
            )

    def add_evidence(self, scope: FhirScope, evidence: EvidenceRef) -> None:
        """Store a citation once. The ID already covers its whole content."""
        _require_owned(scope, evidence.tenant_id, evidence.patient_id)
        row = {**evidence_to_row(evidence), "created_at": self._clock.now_utc()}
        require_storable([row])
        try:
            with self._transaction(scope) as connection:
                if _find_evidence(connection, scope, evidence.evidence_id) is None:
                    connection.execute(insert(evidence_reference_table).values(row))
        except StoredConflictError:
            with self._transaction(scope) as connection:
                if _find_evidence(connection, scope, evidence.evidence_id) is not None:
                    return
            raise ValidationError("Evidence does not match a stored document version.") from None

    def get_evidence(self, scope: FhirScope, evidence_id: str) -> EvidenceRef:
        with self._transaction(scope) as connection:
            row = _find_evidence(connection, scope, evidence_id)
        if row is None:
            raise NotFoundError
        return _evidence_of(row)

    def list_evidence(
        self, scope: FhirScope, after: str | None, limit: int
    ) -> tuple[EvidenceRef, ...]:
        table, version = evidence_reference_table, document_version_table
        key = ("tenant_id", "patient_id", "document_id", "version_id")
        query = (
            select(table)
            .outerjoin(version, and_(*(version.c[name] == table.c[name] for name in key)))
            .where(
                _owned(table, scope),
                or_(table.c.document_id.is_(None), version.c.state.in_(sorted(CITABLE_STATES))),
            )
            .order_by(table.c.evidence_id)
            .limit(limit)
        )
        if after is not None:
            query = query.where(table.c.evidence_id > after)
        with self._transaction(scope) as connection:
            rows = connection.execute(query).mappings().all()
        return tuple(_evidence_of(row) for row in rows)

    @contextmanager
    def _transaction(self, scope: FhirScope) -> Iterator[Connection]:
        with database_errors(), scoped_transaction(self._engine, scope) as connection:
            yield connection

    def _publish(
        self, connection: Connection, scope: FhirScope, kind: DocumentEventType, version: RowView
    ) -> None:
        """Number the change and write its event in the caller's transaction."""
        number: int = connection.execute(
            update(document_table)
            .where(_owned(document_table, scope, document_id=version["document_id"]))
            .values(projection_version=document_table.c.projection_version + 1)
            .returning(document_table.c.projection_version)
        ).scalar_one()
        event = DocumentEvent(
            event_type=kind,
            tenant_id=scope.tenant_id,
            patient_id=scope.patient_id,
            document_id=version["document_id"],
            version_id=version["version_id"],
            content_sha256=version["content_sha256"],
            state=DocumentState(version["state"]),
            projection_version=number,
            occurred_at=self._clock.now_utc(),
        )
        connection.execute(
            insert(outbox_event_table).values(
                event_id=event.event_id,
                tenant_id=event.tenant_id,
                aggregate_id=event.document_id,
                event_type=event.event_type.value,
                payload_json=json.dumps(event.payload(), sort_keys=True),
                schema_version=SCHEMA_VERSION,
                projection_version=event.projection_version,
                created_at=event.occurred_at,
            )
        )


def _require_owned(scope: FhirScope, tenant_id: str, patient_id: str) -> None:
    if not scope.owns(tenant_id, patient_id):
        raise NotFoundError


def _require_same(stored: object, given: object) -> None:
    require(stored == given, "Stored document content cannot be changed.")


def _owned(table: Table, scope: FhirScope, **keys: str) -> ColumnElement[bool]:
    """Filter every query by tenant and patient, also where the database does it again."""
    return and_(
        table.c.tenant_id == scope.tenant_id,
        table.c.patient_id == scope.patient_id,
        *(table.c[name] == value for name, value in keys.items()),
    )


def _lock_document(connection: Connection, scope: FhirScope, document_id: str) -> RowView | None:
    """Serialize the writers of one document. Return its row."""
    query = select(document_table).where(_owned(document_table, scope, document_id=document_id))
    return connection.execute(query.with_for_update()).mappings().one_or_none()


def _find_version(
    connection: Connection, scope: FhirScope, document_id: str, version_id: str
) -> RowView | None:
    table = document_version_table
    query = select(table).where(
        _owned(table, scope, document_id=document_id, version_id=version_id)
    )
    return connection.execute(query).mappings().one_or_none()


def _get_version(
    connection: Connection, scope: FhirScope, document_id: str, version_id: str
) -> RowView:
    row = _find_version(connection, scope, document_id, version_id)
    if row is None:
        raise NotFoundError
    return row


def _update_version(
    connection: Connection, scope: FhirScope, version: RowView, changes: dict[str, Any]
) -> None:
    table = document_version_table
    connection.execute(update(table).where(_of_version(table, scope, version)).values(changes))


def _of_version(table: Table, scope: FhirScope, version: RowView) -> ColumnElement[bool]:
    return _owned(
        table, scope, document_id=version["document_id"], version_id=version["version_id"]
    )


def _parts(
    connection: Connection,
    scope: FhirScope,
    version: RowView,
    table: Table = document_block_table,
) -> list[RowView]:
    query = select(table).where(_of_version(table, scope, version)).order_by(table.c.position)
    return list(connection.execute(query).mappings())


def _insert_parts(connection: Connection, table: Table, version: RowView, rows: list[Row]) -> None:
    owner = {name: version[name] for name in ("tenant_id", "patient_id", "document_id")}
    owner["version_id"] = version["version_id"]
    if rows:
        connection.execute(insert(table), [{**owner, **row} for row in rows])


def _read_parsed(connection: Connection, scope: FhirScope, version: RowView) -> ParsedDocument:
    blocks = _parts(connection, scope, version)
    return parsed_from_rows(version["parser_version"], version["pages_json"], blocks)


def _read_chunks(
    connection: Connection, scope: FhirScope, version: RowView
) -> tuple[ParentChunk, ...]:
    return parents_from_rows(_parts(connection, scope, version, document_chunk_table))


def _evidence_of(row: RowView) -> EvidenceRef:
    """Rebuild a citation and compare its ID, which covers every part of it."""
    evidence = evidence_from_row(row)
    if evidence.evidence_id != row["evidence_id"]:
        raise UpstreamDataError
    return evidence


def _find_evidence(connection: Connection, scope: FhirScope, evidence_id: str) -> RowView | None:
    table = evidence_reference_table
    query = select(table).where(_owned(table, scope, evidence_id=evidence_id))
    return connection.execute(query).mappings().one_or_none()
