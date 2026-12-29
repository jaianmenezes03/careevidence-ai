"""Who may call, for which case, and where decisions are recorded."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from careevidence.domain.entities import ActorContext
from careevidence.domain.errors import CareEvidenceError
from careevidence.domain.validation import require_aware, require_domain_id


@dataclass(frozen=True, slots=True)
class Subject:
    """An authenticated caller. It carries no permission."""

    tenant_id: str
    actor_id: str

    def __post_init__(self) -> None:
        require_domain_id(self.tenant_id)
        require_domain_id(self.actor_id)


@dataclass(frozen=True, slots=True)
class CaseBinding:
    """The one case a gateway serves. The trusted host builds it, never the model."""

    tenant_id: str
    patient_id: str
    request_id: str
    as_of: datetime
    policy_id: str

    def __post_init__(self) -> None:
        for value in (self.tenant_id, self.patient_id, self.request_id, self.policy_id):
            require_domain_id(value)
        require_aware(self.as_of, "as_of")


class ActorDirectory(Protocol):
    """Current roles and assigned patients. It is asked on every call."""

    def find(self, subject: Subject) -> ActorContext | None: ...


class DenialCode(StrEnum):
    """What the caller learns. Different reasons share a code when the difference is a secret."""

    TOOL_NOT_ALLOWED = "tool_not_allowed"
    NOT_FOUND = "not_found"
    INVALID_INPUT = "invalid_input"
    BUDGET_EXHAUSTED = "budget_exhausted"
    LIMIT_REACHED = "limit_reached"
    UNAVAILABLE = "unavailable"


class DenialReason(StrEnum):
    """What the audit records."""

    UNKNOWN_TOOL = "unknown_tool"
    UNKNOWN_ACTOR = "unknown_actor"
    ROLE = "role"
    PATIENT_SCOPE = "patient_scope"
    INPUT_SCHEMA = "input_schema"
    OTHER_CASE = "other_case"
    BUDGET = "budget"
    MISSING_RECORD = "missing_record"
    TRAVERSAL_LIMIT = "traversal_limit"
    OUTPUT_LIMIT = "output_limit"
    TIME_LIMIT = "time_limit"
    OUTPUT_SCHEMA = "output_schema"
    INTERNAL = "internal"


_CODES = {
    DenialReason.UNKNOWN_TOOL: DenialCode.TOOL_NOT_ALLOWED,
    DenialReason.UNKNOWN_ACTOR: DenialCode.TOOL_NOT_ALLOWED,
    DenialReason.ROLE: DenialCode.TOOL_NOT_ALLOWED,
    DenialReason.PATIENT_SCOPE: DenialCode.NOT_FOUND,
    DenialReason.OTHER_CASE: DenialCode.NOT_FOUND,
    DenialReason.MISSING_RECORD: DenialCode.NOT_FOUND,
    DenialReason.INPUT_SCHEMA: DenialCode.INVALID_INPUT,
    DenialReason.BUDGET: DenialCode.BUDGET_EXHAUSTED,
    DenialReason.TRAVERSAL_LIMIT: DenialCode.LIMIT_REACHED,
    DenialReason.OUTPUT_LIMIT: DenialCode.LIMIT_REACHED,
    DenialReason.TIME_LIMIT: DenialCode.LIMIT_REACHED,
    DenialReason.OUTPUT_SCHEMA: DenialCode.UNAVAILABLE,
    DenialReason.INTERNAL: DenialCode.UNAVAILABLE,
}


def code_of(reason: DenialReason) -> DenialCode:
    return _CODES.get(reason, DenialCode.UNAVAILABLE)


class ToolDeniedError(CareEvidenceError):
    """The only error a gateway raises. It says no more than its code."""

    def __init__(self, code: DenialCode) -> None:
        super().__init__("The tool call was denied.", code=code.value)


@dataclass(frozen=True, slots=True)
class AuditRecord:
    """One decision, with IDs, hashes and counts but no names, text or arguments."""

    recorded_at: datetime
    tenant_id: str
    actor_id: str
    request_id: str
    tool: str | None  # None when the tool is unknown, because the model wrote that name
    definition_sha256: str | None
    denied: DenialReason | None
    error_type: str | None = None
    arguments_sha256: str | None = None  # only for arguments that passed every check
    output_sha256: str | None = None
    record_count: int = 0
    byte_count: int = 0


class AuditSink(Protocol):
    """Writes a decision or raises. A gateway returns no data when it raises."""

    def write(self, record: AuditRecord) -> None: ...
