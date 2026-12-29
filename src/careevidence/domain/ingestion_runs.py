"""Ingestion runs: one durable workflow for one outbox event (ADR-027, pure stdlib)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from careevidence.domain.validation import require_domain_id, require_sha256


class IngestionRunStatus(StrEnum):
    """Official state of a run, kept in PostgreSQL."""

    REQUESTED = "REQUESTED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELED = "CANCELED"

    @property
    def is_final(self) -> bool:
        return self not in (IngestionRunStatus.REQUESTED, IngestionRunStatus.RUNNING)


class WorkflowState(StrEnum):
    """What the workflow engine knows about a run."""

    MISSING = "missing"
    OPEN = "open"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELED = "canceled"


@dataclass(frozen=True, slots=True)
class IngestionRequest:
    """What a workflow needs to start: opaque IDs and a hash, never document text."""

    event_id: str
    tenant_id: str
    patient_id: str
    document_id: str
    version_id: str
    content_sha256: str

    def __post_init__(self) -> None:
        for value in (
            self.event_id,
            self.tenant_id,
            self.patient_id,
            self.document_id,
            self.version_id,
        ):
            require_domain_id(value)
        require_sha256(self.content_sha256)

    @property
    def run_id(self) -> str:
        """Also the workflow ID. The same event always gives the same one, and it names nobody."""
        material = [self.tenant_id, self.document_id, self.version_id, self.event_id]
        canonical = json.dumps(material, separators=(",", ":"))
        return f"ingestion_{hashlib.sha256(canonical.encode()).hexdigest()[:40]}"


@dataclass(frozen=True, slots=True)
class PendingIngestion:
    """An outbox event to dispatch. ``request`` is empty when the event cannot be read."""

    event_id: str
    created_at: datetime
    request: IngestionRequest | None
