"""Core domain records and value objects (pure stdlib, framework-independent)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class Role(StrEnum):
    """Application authorization roles aligned with the threat model."""

    REVIEWER = "reviewer"
    INGESTION_OPERATOR = "ingestion_operator"
    EVAL_ENGINEER = "eval_engineer"
    ADMIN = "admin"
    PUBLIC_DEMO = "public_demo"


PATIENT_READING_ROLES = frozenset({Role.REVIEWER, Role.ADMIN, Role.PUBLIC_DEMO})


class RunStatus(StrEnum):
    """Durable lifecycle states for a prior-authorization documentation run."""

    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    AWAITING_REVIEW = "AWAITING_REVIEW"
    FINALIZED = "FINALIZED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class RequirementStatus(StrEnum):
    """Deterministic documentation status for an administrative requirement."""

    PRESENT = "PRESENT"
    MISSING = "MISSING"
    CONTRADICTORY = "CONTRADICTORY"
    UNVERIFIED = "UNVERIFIED"


class ReviewDecision(StrEnum):
    """Human reviewer decision enum."""

    ACCEPT_DRAFT = "ACCEPT_DRAFT"
    REQUEST_CORRECTION = "REQUEST_CORRECTION"
    REJECT_DRAFT = "REJECT_DRAFT"


@dataclass(frozen=True, slots=True)
class ActorContext:
    """Authenticated caller scope enforced across API, use cases, and repositories."""

    actor_id: str
    tenant_id: str
    roles: frozenset[Role]
    assigned_patient_ids: frozenset[str] = field(default_factory=frozenset)

    def can_access_patient(self, tenant_id: str, patient_id: str) -> bool:
        """Single patient access rule: same tenant, reading role and explicit assignment.

        An empty assignment grants no patient, whatever the role.
        """
        return (
            self.tenant_id == tenant_id
            and not self.roles.isdisjoint(PATIENT_READING_ROLES)
            and patient_id in self.assigned_patient_ids
        )


@dataclass(frozen=True, slots=True)
class EvidenceRequirement:
    """Single administrative requirement evaluated for a documentation draft."""

    requirement_id: str
    status: RequirementStatus
    summary: str
    evidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SyntheticCase:
    """Synthetic prior-authorization documentation case.

    ``document_count`` is how many documents the records have for the patient of the case.
    ``request_title`` is the name of the requested service, or None when no record gives it.
    """

    case_id: str
    tenant_id: str
    patient_id: str
    service_request_ref: str
    policy_family: str
    created_at: datetime
    document_count: int = 0
    request_title: str | None = None


@dataclass(frozen=True, slots=True)
class CaseRun:
    """Durable, version-pinned case run record."""

    run_id: str
    case_id: str
    tenant_id: str
    actor_id: str
    policy_id: str
    as_of: datetime
    configuration_id: str
    status: RunStatus
    idempotency_key: str
    request_fingerprint: str
    created_at: datetime
    draft_revision: int = 0
