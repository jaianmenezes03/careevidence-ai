"""Keep a derived projection equal to the documents in the system of record (ADR-021).

An event only says that a document changed. The consumer reads the document again and writes it
whole, if it is newer than what the backend has. So duplicate, shuffled and late events all end
in the same state, and a withdrawn document cannot come back.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from careevidence.domain.documents import ChildChunk, ParentChunk, RowSpan, TextSpan
from careevidence.domain.errors import NotFoundError, UpstreamDataError, ValidationError
from careevidence.domain.fhir import FhirScope
from careevidence.domain.ports import (
    DocumentSnapshotSource,
    ProjectionEventSource,
    ProjectionStore,
)
from careevidence.domain.projections import (
    DocumentKey,
    DocumentSnapshot,
    PendingProjection,
    ProjectedEntity,
    ProjectionKind,
    ProjectionLag,
    ProjectionRecord,
    VersionSnapshot,
)
from careevidence.telemetry.logging import get_logger

PAGE_SIZE = 100
_ACTOR = "projection_consumer"
# The fault of one document, which must not stop the others. An outage still ends the run.
_DOCUMENT_ERRORS = (NotFoundError, UpstreamDataError, ValidationError)
_log = get_logger("careevidence.projections")


@dataclass(slots=True)
class ProjectionReport:
    """``current`` events changed nothing, because the backend was already as new.

    ``failed`` events wait for the next run, because their document could not be copied.
    """

    applied: int = 0
    current: int = 0
    unreadable: int = 0
    failed: int = 0


@dataclass(slots=True)
class ReconciliationReport:
    checked: int = 0
    repaired: int = 0
    failed: int = 0


class ProjectDocumentsUseCase:
    """Apply the pending events of one backend, once through."""

    def __init__(
        self,
        events: ProjectionEventSource,
        documents: DocumentSnapshotSource,
        store: ProjectionStore,
    ) -> None:
        self._events = events
        self._documents = documents
        self._store = store

    def execute(self) -> ProjectionReport:
        """An event is acknowledged only after the write, so a crash repeats it."""
        report = ProjectionReport()
        for event in self._pending():
            if event.key is None:
                report.unreadable += 1
                continue
            try:
                applied = self._apply(event, event.key)
            except _DOCUMENT_ERRORS as error:
                _log.error("projection_event_failed", event_id=event.event_id, error=error.code)
                report.failed += 1
                continue
            if applied:
                report.applied += 1
            else:
                report.current += 1
            self._events.acknowledge(self._store.name, event.event_id)
        return report

    def lag(self) -> ProjectionLag:
        return self._events.lag(self._store.name)

    def _apply(self, event: PendingProjection, key: DocumentKey) -> bool:
        scope = _scope(key)
        stored = self._store.get(scope, key.document_id)
        if stored is not None and stored.version >= event.projection_version:
            return False
        snapshot = self._documents.read_snapshot(scope, key.document_id)
        return self._store.apply(scope, project_document(snapshot))

    def _pending(self) -> Iterator[PendingProjection]:
        last: PendingProjection | None = None
        while page := self._events.pending(self._store.name, last, PAGE_SIZE):
            yield from page
            last = page[-1]


class ReconcileProjectionUseCase:
    """Compare every document with its projection and write again what differs.

    On an empty backend this is a full rebuild.
    """

    def __init__(
        self,
        events: ProjectionEventSource,
        documents: DocumentSnapshotSource,
        store: ProjectionStore,
    ) -> None:
        self._events = events
        self._documents = documents
        self._store = store

    def execute(self) -> ReconciliationReport:
        report = ReconciliationReport()
        for key in self._keys():
            report.checked += 1
            try:
                report.repaired += self._repair(key)
            except _DOCUMENT_ERRORS as error:
                _log.error("projection_repair_failed", error=error.code)
                report.failed += 1
        return report

    def _repair(self, key: DocumentKey) -> bool:
        scope = _scope(key)
        expected = project_document(self._documents.read_snapshot(scope, key.document_id))
        if self._store.get(scope, key.document_id) == expected:
            return False
        return self._store.repair(scope, expected)

    def _keys(self) -> Iterator[DocumentKey]:
        last: DocumentKey | None = None
        while page := self._events.documents(last, PAGE_SIZE):
            yield from page
            last = page[-1]


def project_document(snapshot: DocumentSnapshot) -> ProjectedEntity:
    """Turn a document into bounded records: one for each version and one for each chunk."""
    if snapshot.tombstoned_at is not None:
        return ProjectedEntity(snapshot.document_id, snapshot.projection_version, tombstoned=True)
    records: list[ProjectionRecord] = []
    for held in snapshot.versions:
        records.append(_version_record(held))
        records += [
            _chunk_record(held, parent, child)
            for parent in held.chunks
            for child in parent.children
        ]
    # One order everywhere, so that a copy can be compared with its source.
    records.sort(key=lambda record: (record.kind.value, record.record_id))
    return ProjectedEntity(snapshot.document_id, snapshot.projection_version, tuple(records))


def _version_record(held: VersionSnapshot) -> ProjectionRecord:
    version = held.version
    return ProjectionRecord(
        ProjectionKind.DOCUMENT_VERSION,
        version.version_id,
        {
            "document_id": version.document_id,
            "version_id": version.version_id,
            "content_sha256": version.content_sha256,
            "media_type": version.media_type,
            "recorded_at": version.recorded_at.isoformat(),
            "effective_at": version.effective_at.isoformat() if version.effective_at else None,
            "supersedes": version.supersedes,
            "state": held.state.value,
        },
    )


def _chunk_record(
    held: VersionSnapshot, parent: ParentChunk, child: ChildChunk
) -> ProjectionRecord:
    version = held.version
    return ProjectionRecord(
        ProjectionKind.CHUNK,
        # Two versions of a document can hold the same chunk.
        f"{version.version_id}/{child.chunk_id}",
        {
            "document_id": version.document_id,
            "version_id": version.version_id,
            "chunk_id": child.chunk_id,
            "parent_id": parent.parent_id,
            "title": parent.title,
            "sibling_order": child.sibling_order,
            "text": child.text,
            "chunk_hash": child.chunk_hash,
            "splitter_version": child.splitter_version,
            "sources": [_source(source) for source in child.sources],
        },
    )


def _source(source: TextSpan | RowSpan) -> dict[str, Any]:
    if isinstance(source, TextSpan):
        return {"block_id": source.block_id, "start": source.start, "end": source.end}
    return {
        "block_id": source.block_id,
        "first_row": source.first_row,
        "last_row": source.last_row,
    }


def _scope(key: DocumentKey) -> FhirScope:
    return FhirScope(_ACTOR, key.tenant_id, key.patient_id)
