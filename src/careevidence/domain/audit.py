"""Access audit records (ADR-010, pure stdlib)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from careevidence.domain.validation import require, require_aware


class AuditAction(StrEnum):
    """What the caller tried to read."""

    READ_EVIDENCE = "evidence.read"
    LIST_EVIDENCE = "evidence.list"
    READ_GRAPH = "case_graph.read"
    READ_RETRIEVAL = "retrieval_result.read"
    LIST_VERSIONS = "document.list_versions"
    COMPARE_VERSIONS = "document.compare_versions"
    READ_DOCUMENT = "document.read_content"
    READ_AUDIT = "run_audit.read"


class AuditOutcome(StrEnum):
    """How it ended. ``INVALID`` means that the stored record failed its own checks."""

    ALLOWED = "allowed"
    DENIED = "denied"
    INVALID = "invalid"


@dataclass(frozen=True, slots=True)
class AuditEvent:
    """One access, described only by opaque IDs. It never holds a quote or a name.

    ``run_id`` is None when the read did not come from a run.
    """

    audit_id: str
    tenant_id: str
    actor_id: str
    action: AuditAction
    resource_ref: str
    outcome: AuditOutcome
    correlation_id: str
    created_at: datetime
    run_id: str | None = None

    def __post_init__(self) -> None:
        limits = (
            (self.audit_id, 64),
            (self.tenant_id, 64),
            (self.actor_id, 64),
            (self.resource_ref, 128),
            (self.correlation_id, 64),
            *(() if self.run_id is None else ((self.run_id, 64),)),
        )
        require(
            all(0 < len(value) <= limit for value, limit in limits),
            "An audit field is empty or too long.",
        )
        require_aware(self.created_at, "created_at")


@dataclass(frozen=True, slots=True)
class AuditFilter:
    """An action is free text, so one that this version does not know finds nothing."""

    action: str | None = None
    outcome: AuditOutcome | None = None


@dataclass(frozen=True, slots=True)
class AuditPosition:
    """Where a page ended. The ID separates events of the same moment."""

    at: datetime
    audit_id: str

    @classmethod
    def of(cls, event: AuditEvent) -> AuditPosition:
        return cls(event.created_at, event.audit_id)
