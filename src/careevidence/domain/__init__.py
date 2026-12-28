"""Pure domain entities, statuses, errors, and repository ports."""

from careevidence.domain.entities import (
    ActorContext,
    CaseRun,
    EvidenceRequirement,
    RequirementStatus,
    ReviewDecision,
    Role,
    RunStatus,
    SyntheticCase,
)
from careevidence.domain.errors import (
    AuthorizationError,
    CareEvidenceError,
    IdempotencyConflictError,
    NotFoundError,
    ValidationError,
)
from careevidence.domain.ports import CaseRepository, ClockPort, HealthCheckPort, RunRepository

__all__ = [
    "ActorContext",
    "AuthorizationError",
    "CareEvidenceError",
    "CaseRepository",
    "CaseRun",
    "ClockPort",
    "EvidenceRequirement",
    "HealthCheckPort",
    "IdempotencyConflictError",
    "NotFoundError",
    "RequirementStatus",
    "ReviewDecision",
    "Role",
    "RunRepository",
    "RunStatus",
    "SyntheticCase",
    "ValidationError",
]
