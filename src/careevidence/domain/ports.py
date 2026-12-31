"""Abstract ports implemented by adapters (Dependency Inversion Principle)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from careevidence.domain.audit import AuditEvent, AuditFilter, AuditPosition
from careevidence.domain.documents import (
    DocumentState,
    DocumentSummary,
    DocumentVersion,
    ParentChunk,
    ParsedDocument,
)
from careevidence.domain.entities import CaseRun, SyntheticCase
from careevidence.domain.errors import QuarantineReason
from careevidence.domain.evidence import CitedSource, EvidenceRef, FhirLocator, PolicyLocator
from careevidence.domain.fhir import (
    DocumentFilters,
    FhirReference,
    FhirScope,
    PatientContext,
    ResourceView,
)
from careevidence.domain.ingestion_runs import (
    IngestionRequest,
    IngestionRunStatus,
    PendingIngestion,
    WorkflowState,
)
from careevidence.domain.projections import (
    DocumentKey,
    DocumentSnapshot,
    PendingProjection,
    ProjectedEntity,
    ProjectionKind,
    ProjectionLag,
    ProjectionRecord,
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

    def list_by_cases(self, *, tenant_id: str, case_ids: frozenset[str]) -> list[CaseRun]:
        """Return the runs of those cases, in the order they were created."""
        ...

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


class AuditLogPort(Protocol):
    """Appends access events. It returns only when the event is stored, and raises otherwise."""

    def record(self, event: AuditEvent) -> None: ...


class AuditTrailPort(Protocol):
    """Reads the access events of one run, the newest first."""

    def list_run(
        self,
        tenant_id: str,
        run_id: str,
        chosen: AuditFilter,
        after: AuditPosition | None,
        limit: int,
    ) -> tuple[AuditEvent, ...]:
        """Return at most ``limit`` events that are older than ``after``."""
        ...


class ObjectStorePort(Protocol):
    """Immutable originals, addressed only by keys built from a ``DocumentVersion``.

    Writing different bytes to an existing key and reading bytes that no longer match the
    recorded hash are both errors.
    """

    def put(self, version: DocumentVersion, content: bytes) -> None: ...

    def read(self, version: DocumentVersion) -> bytes: ...


class DocumentRepository(Protocol):
    """Single-patient document metadata.

    Missing, foreign-tenant and foreign-patient records all raise ``NotFoundError``. Every
    document change commits together with its outbox event. Stored content is immutable:
    saving the same thing again does nothing, and saving something else is refused.
    """

    def add_version(self, scope: FhirScope, version: DocumentVersion) -> None: ...

    def get_version(
        self, scope: FhirScope, document_id: str, version_id: str
    ) -> DocumentVersion: ...

    def list_versions(self, scope: FhirScope, document_id: str) -> tuple[DocumentVersion, ...]:
        """Return every version of one document, in the order they were recorded."""
        ...

    def find_same_content(self, scope: FhirScope, version: DocumentVersion) -> tuple[str, ...]:
        """Return the other documents of the same patient that hold the same bytes.

        It never looks further, so nobody learns that another patient or tenant has the file.
        """
        ...

    def get_state(self, scope: FhirScope, document_id: str, version_id: str) -> DocumentState: ...

    def set_state(
        self,
        scope: FhirScope,
        document_id: str,
        version_id: str,
        target: DocumentState,
        reason: QuarantineReason | None = None,
    ) -> None:
        """Change the state. ``FAILED``, and only it, needs a reason."""
        ...

    def get_failure_reason(
        self, scope: FhirScope, document_id: str, version_id: str
    ) -> QuarantineReason | None:
        """Return why the version is ``FAILED``. Failures older than this record have none."""
        ...

    def list_documents(self, scope: FhirScope) -> tuple[DocumentSummary, ...]:
        """Return every document of the patient, withdrawn ones too, ordered by ID."""
        ...

    def tombstone(self, scope: FhirScope, document_id: str, at: datetime) -> None:
        """Withdraw a document for good, keeping all its content.

        It takes no new version after that. Repeating it does nothing and keeps the first date.
        """
        ...

    def get_tombstone(self, scope: FhirScope, document_id: str) -> datetime | None: ...

    def save_parsed(
        self, scope: FhirScope, document_id: str, version_id: str, parsed: ParsedDocument
    ) -> None: ...

    def get_parsed(self, scope: FhirScope, document_id: str, version_id: str) -> ParsedDocument: ...

    def save_chunks(
        self,
        scope: FhirScope,
        document_id: str,
        version_id: str,
        parents: tuple[ParentChunk, ...],
    ) -> None: ...

    def get_chunks(
        self, scope: FhirScope, document_id: str, version_id: str
    ) -> tuple[ParentChunk, ...]: ...

    def add_evidence(self, scope: FhirScope, evidence: EvidenceRef) -> None: ...

    def get_evidence(self, scope: FhirScope, evidence_id: str) -> EvidenceRef: ...

    def list_evidence(
        self, scope: FhirScope, after: str | None, limit: int
    ) -> tuple[EvidenceRef, ...]:
        """Return the citations after an ID, in ID order. Those of an unusable document are out."""
        ...


class PatientContextPort(Protocol):
    """The part of ``FhirReadPort`` that a reader of whole cases needs."""

    def get_patient_context(
        self, scope: FhirScope, request_id: str, as_of: datetime
    ) -> PatientContext: ...


class RecordCitationPort(Protocol):
    """Reads the value a citation of a FHIR record points to, for one patient."""

    def read_cited(self, scope: FhirScope, locator: FhirLocator) -> CitedSource: ...


class PolicyCitationPort(Protocol):
    """Reads the section a citation of a policy points to. Policies belong to no patient."""

    def read_cited(self, locator: PolicyLocator) -> CitedSource: ...


class IngestionRunStore(Protocol):
    """Outbox events that ask for an ingestion, and the runs they create."""

    def pending(self, after: PendingIngestion | None, limit: int) -> list[PendingIngestion]:
        """Return committed events with no accepted workflow, oldest first."""
        ...

    def claim(self, request: IngestionRequest) -> IngestionRunStatus | None:
        """Create the run of an event once and return its status.

        ``None`` means that another run of the same document version is still active.
        """
        ...

    def mark_accepted(self, request: IngestionRequest) -> None:
        """Record that the workflow exists: the event is published and the run is running."""
        ...

    def active(self, after_run_id: str, limit: int) -> list[IngestionRequest]:
        """Return runs without a final state, ordered by ID."""
        ...

    def finish(self, run_id: str, status: IngestionRunStatus) -> None:
        """Set the final state. A run that already has one keeps it."""
        ...


class WorkflowStarterPort(Protocol):
    """Starts durable workflows. A failure to reach the engine is ``UpstreamUnavailableError``."""

    async def start(self, request: IngestionRequest) -> None:
        """Return once the workflow exists. Starting it again, open or closed, does nothing."""
        ...

    async def state(self, run_id: str) -> WorkflowState: ...


class DocumentIntakePort(Protocol):
    """Decides whether a file may go further. A refusal is a ``QuarantineError``."""

    def check_received(self, content: bytes, version: DocumentVersion) -> None:
        """Refuse what must not even be stored, without opening the file."""
        ...

    def inspect(self, content: bytes, version: DocumentVersion) -> int:
        """Return the number of pages of a file that is safe to parse."""
        ...

    def text_coverage(self, content: bytes, parsed: ParsedDocument) -> float:
        """Return how much of the text of the file the parser found, from 0 to 1."""
        ...


class DocumentParserPort(Protocol):
    """Turns original bytes into structured blocks. The output is untrusted."""

    def parse(self, content: bytes, media_type: str) -> ParsedDocument: ...


class DocumentSnapshotSource(Protocol):
    """Read a whole document from the system of record."""

    def read_snapshot(self, scope: FhirScope, document_id: str) -> DocumentSnapshot:
        """Return one consistent state, or raise ``NotFoundError``."""
        ...


class ProjectionEventSource(Protocol):
    """The outbox as one projection backend sees it. It holds IDs only, never patient text."""

    def pending(
        self, backend: str, after: PendingProjection | None, limit: int
    ) -> list[PendingProjection]:
        """Return events that the backend has not acknowledged, in a stable order."""
        ...

    def acknowledge(self, backend: str, event_id: str) -> None:
        """Remember that the backend applied an event. Repeating it changes nothing."""
        ...

    def lag(self, backend: str) -> ProjectionLag: ...

    def documents(self, after: DocumentKey | None, limit: int) -> list[DocumentKey]:
        """Return every document that ever had an event, in a stable order."""
        ...


class ProjectionStore(Protocol):
    """A derived copy of patient data. The scope is mandatory in every call."""

    @property
    def name(self) -> str: ...

    def apply(self, scope: FhirScope, entity: ProjectedEntity) -> bool:
        """Replace the entity if this one is newer. Return whether it was written."""
        ...

    def repair(self, scope: FhirScope, entity: ProjectedEntity) -> bool:
        """Like ``apply``, but also replace a copy of the same version."""
        ...

    def get(self, scope: FhirScope, entity_id: str) -> ProjectedEntity | None: ...

    def find(self, scope: FhirScope, kind: ProjectionKind) -> tuple[ProjectionRecord, ...]:
        """Return the records of one kind, ordered by entity and record ID."""
        ...
