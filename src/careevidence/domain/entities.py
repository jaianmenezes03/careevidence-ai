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

    def can_access_case(self, tenant_id: str, patient_id: str) -> bool:
        """Return True iff the actor belongs to the tenant and is authorized for the patient."""
        if self.tenant_id != tenant_id:
            return False
        if Role.ADMIN in self.roles:
            return True
        if Role.REVIEWER in self.roles or Role.PUBLIC_DEMO in self.roles:
            return not self.assigned_patient_ids or patient_id in self.assigned_patient_ids
        return False


@dataclass(frozen=True, slots=True)
class EvidenceRequirement:
    """Single administrative requirement evaluated for a documentation draft."""

    requirement_id: str
    status: RequirementStatus
    summary: str
    evidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SyntheticCase:
    """Synthetic prior-authorization documentation case."""

    case_id: str
    tenant_id: str
    patient_id: str
    service_request_ref: str
    policy_family: str
    created_at: datetime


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
