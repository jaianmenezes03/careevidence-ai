"""Derived copies of patient data that can always be built again (ADR-021, pure stdlib)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from careevidence.domain.documents import DocumentState, DocumentVersion, ParentChunk
from careevidence.domain.validation import require, require_aware, require_domain_id


class ProjectionKind(StrEnum):
    FHIR_RESOURCE = "fhir_resource"
    DOCUMENT_VERSION = "document_version"
    CHUNK = "chunk"


@dataclass(frozen=True, slots=True)
class ProjectionRecord:
    """One small JSON record. The body holds only JSON types, so every backend returns it equal."""

    kind: ProjectionKind
    record_id: str
    body: Mapping[str, Any] = field(repr=False)

    def __post_init__(self) -> None:
        require(bool(self.record_id), "A projected record needs an ID.")


@dataclass(frozen=True, slots=True)
class ProjectedEntity:
    """Everything a backend keeps about one document or resource, replaced as a whole.

    ``version`` only grows. A withdrawn entity keeps its version and no record, so a late event
    finds a newer version and cannot bring it back.
    """

    entity_id: str
    version: int
    records: tuple[ProjectionRecord, ...] = ()
    tombstoned: bool = False

    def __post_init__(self) -> None:
        require(bool(self.entity_id), "A projected entity needs an ID.")
        require(self.version >= 1, "Projection versions start at 1.")
        require(not (self.tombstoned and self.records), "A withdrawn entity has no records.")
        keys = [(record.kind, record.record_id) for record in self.records]
        require(len(set(keys)) == len(keys), "Duplicate projected record.")


@dataclass(frozen=True, slots=True)
class VersionSnapshot:
    version: DocumentVersion
    state: DocumentState
    chunks: tuple[ParentChunk, ...]


@dataclass(frozen=True, slots=True)
class DocumentSnapshot:
    """The whole state of one document at one ``projection_version``, read in one transaction."""

    document_id: str
    projection_version: int
    tombstoned_at: datetime | None
    versions: tuple[VersionSnapshot, ...]


@dataclass(frozen=True, slots=True)
class DocumentKey:
    """Where a changed document is. It is all that a consumer takes from an event."""

    tenant_id: str
    patient_id: str
    document_id: str

    def __post_init__(self) -> None:
        for value in (self.tenant_id, self.patient_id, self.document_id):
            require_domain_id(value)


@dataclass(frozen=True, slots=True)
class PendingProjection:
    """An event that a backend has not applied. ``key`` is empty when it cannot be read."""

    event_id: str
    created_at: datetime
    projection_version: int
    key: DocumentKey | None

    def __post_init__(self) -> None:
        require_aware(self.created_at, "created_at")


@dataclass(frozen=True, slots=True)
class ProjectionLag:
    """How far a backend is behind the outbox."""

    pending_events: int
    oldest_pending_at: datetime | None
