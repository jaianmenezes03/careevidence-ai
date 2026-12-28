"""Abstract ports implemented by adapters (Dependency Inversion Principle)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from careevidence.domain.entities import CaseRun, SyntheticCase
from careevidence.domain.fhir import (
    DocumentFilters,
    FhirReference,
    FhirScope,
    PatientContext,
    ResourceView,
)


class ClockPort(Protocol):
    """Provides current UTC timestamps."""

    def now_utc(self) -> datetime: ...


class HealthCheckPort(Protocol):
    """Checks readiness of a backing dependency."""

    @property
    def name(self) -> str: ...

    def is_ready(self) -> bool: ...


class CaseRepository(Protocol):
    """Tenant-scoped persistence port for synthetic cases."""

    def list_by_tenant(self, tenant_id: str) -> list[SyntheticCase]: ...

    def get_by_id(self, *, tenant_id: str, case_id: str) -> SyntheticCase | None: ...


class RunRepository(Protocol):
    """Tenant-scoped persistence port for durable case runs."""

    def get_by_idempotency_key(
        self,
        *,
        tenant_id: str,
        actor_id: str,
        case_id: str,
        idempotency_key: str,
    ) -> CaseRun | None: ...

    def save(self, run: CaseRun) -> None: ...

    def get_by_id(self, *, tenant_id: str, run_id: str) -> CaseRun | None: ...


class FhirReadPort(Protocol):
    """Read-only, single-patient FHIR access.

    Missing, foreign-tenant and foreign-patient resources all raise ``NotFoundError``.
    """

    def get_patient_context(
        self, scope: FhirScope, request_id: str, as_of: datetime
    ) -> PatientContext: ...

    def read_resource(
        self, scope: FhirScope, reference: FhirReference, version: str | None = None
    ) -> ResourceView: ...

    def list_documents(
        self, scope: FhirScope, patient_id: str, filters: DocumentFilters
    ) -> tuple[ResourceView, ...]: ...
