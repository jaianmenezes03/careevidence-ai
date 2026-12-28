"""FHIR R4 identity, scope and versioned read models (pure stdlib)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum

from careevidence.domain.entities import ActorContext, Role
from careevidence.domain.errors import NotFoundError, ValidationError
from careevidence.domain.validation import require, require_aware

FHIR_BASE = "https://careevidence.example/fhir"
DOMAIN_ID_SYSTEM = f"{FHIR_BASE}/identifier/domain-id"
TENANT_SYSTEM = f"{FHIR_BASE}/CodeSystem/tenant"
RECORDED_AT_URL = f"{FHIR_BASE}/StructureDefinition/recorded-at"

_DOMAIN_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")
_FHIR_ID = re.compile(r"(?=.*[A-Za-z0-9])[A-Za-z0-9.-]{1,64}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_READING_ROLES = frozenset({Role.REVIEWER, Role.ADMIN, Role.PUBLIC_DEMO})


class ResourceType(StrEnum):
    """FHIR resource types the platform is allowed to read."""

    PATIENT = "Patient"
    ENCOUNTER = "Encounter"
    SERVICE_REQUEST = "ServiceRequest"
    OBSERVATION = "Observation"
    DIAGNOSTIC_REPORT = "DiagnosticReport"
    CONDITION = "Condition"
    DOCUMENT_REFERENCE = "DocumentReference"
    COVERAGE = "Coverage"
    ORGANIZATION = "Organization"
    PRACTITIONER = "Practitioner"
    QUESTIONNAIRE = "Questionnaire"
    QUESTIONNAIRE_RESPONSE = "QuestionnaireResponse"


def to_fhir_id(domain_id: str) -> str:
    """Map a domain ID to a FHIR-safe ID. '.' is reserved for '_', so it is reversible."""
    require(_DOMAIN_ID.fullmatch(domain_id) is not None, "Invalid domain identifier.")
    return domain_id.replace("_", ".")


def from_fhir_id(fhir_id: str) -> str:
    """Recover the domain ID produced by :func:`to_fhir_id`."""
    domain_id = fhir_id.replace(".", "_")
    require(
        "_" not in fhir_id and _DOMAIN_ID.fullmatch(domain_id) is not None,
        "FHIR identifier does not map to a domain identifier.",
    )
    return domain_id


@dataclass(frozen=True, slots=True)
class FhirReference:
    """Relative reference to an allowlisted resource, optionally version-specific."""

    resource_type: ResourceType
    resource_id: str
    version: str | None = None

    def __post_init__(self) -> None:
        require(_FHIR_ID.fullmatch(self.resource_id) is not None, "Invalid FHIR reference.")
        if self.version is not None:
            require(_FHIR_ID.fullmatch(self.version) is not None, "Invalid FHIR version.")

    @classmethod
    def parse(cls, value: str) -> FhirReference:
        """Parse 'Type/id' or 'Type/id/_history/version'; reject every other form."""
        parts = value.split("/")
        require(
            len(parts) == 2 or (len(parts) == 4 and parts[2] == "_history"),
            "Unsupported FHIR reference form.",
        )
        try:
            resource_type = ResourceType(parts[0])
        except ValueError as exc:
            raise ValidationError("Unsupported FHIR resource type.") from exc
        return cls(resource_type, parts[1], parts[3] if len(parts) == 4 else None)

    def unversioned(self) -> FhirReference:
        return replace(self, version=None)

    def __str__(self) -> str:
        base = f"{self.resource_type.value}/{self.resource_id}"
        return base if self.version is None else f"{base}/_history/{self.version}"


@dataclass(frozen=True, slots=True)
class FhirScope:
    """Single-patient read scope. Build it with :meth:`for_actor`."""

    actor_id: str
    tenant_id: str
    patient_id: str

    @classmethod
    def for_actor(cls, actor: ActorContext, patient_id: str) -> FhirScope:
        """Grant scope only for an explicitly assigned patient, whatever the role."""
        if not (actor.roles & _READING_ROLES) or patient_id not in actor.assigned_patient_ids:
            raise NotFoundError
        return cls(actor.actor_id, actor.tenant_id, patient_id)

    def owns(self, tenant_id: str, patient_id: str) -> bool:
        return self.tenant_id == tenant_id and self.patient_id == patient_id


@dataclass(frozen=True, slots=True)
class SourcePointer:
    """Exact, hash-verified origin of a resource version."""

    reference: FhirReference
    source_system: str
    content_sha256: str
    recorded_at: datetime
    effective_at: datetime | None = None

    def __post_init__(self) -> None:
        require(self.reference.version is not None, "Source pointers must be version-specific.")
        require(_SHA256.fullmatch(self.content_sha256) is not None, "Invalid content hash.")
        require_aware(self.recorded_at, "recorded_at")
        if self.effective_at is not None:
            require_aware(self.effective_at, "effective_at")


@dataclass(frozen=True, slots=True)
class ResourceView:
    """Minimal projection of a validated resource version."""

    pointer: SourcePointer
    status: str | None
    attributes: tuple[tuple[str, str], ...] = field(default=(), repr=False)
    links: tuple[FhirReference, ...] = ()


@dataclass(frozen=True, slots=True)
class DocumentFilters:
    """Closed set of document filters; free-form FHIR search is not supported."""

    as_of: datetime
    document_type: str | None = None
    encounter: FhirReference | None = None

    def __post_init__(self) -> None:
        require_aware(self.as_of, "as_of")


@dataclass(frozen=True, slots=True)
class PatientContext:
    """Point-in-time resources relevant to one service request."""

    scope: FhirScope
    as_of: datetime
    request: ResourceView
    resources: tuple[ResourceView, ...]
    documents: tuple[ResourceView, ...]
