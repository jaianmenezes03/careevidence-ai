"""Read one citation, or the original it points to, for an actor assigned to the patient.

A citation that is missing, belongs to someone else or comes from a document that is not usable
gives the same ``NotFoundError``. One that no longer matches its document is an
``UpstreamDataError``, which only a caller with access to the patient can see.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from careevidence.application.audit import AuditedReader, audit_reference
from careevidence.application.scopes import first_visible, is_domain_id, readable_version
from careevidence.domain.audit import AuditAction
from careevidence.domain.documents import DocumentVersion
from careevidence.domain.entities import ActorContext, SyntheticCase
from careevidence.domain.errors import NotFoundError, UpstreamDataError, ValidationError
from careevidence.domain.evidence import CitedSource, EvidenceRef, FhirLocator, PageLocator
from careevidence.domain.fhir import FhirScope
from careevidence.domain.ports import (
    DocumentRepository,
    ObjectStorePort,
    PolicyCitationPort,
    RecordCitationPort,
)
from careevidence.evidence.verification import require_same_source, require_verified

_EVIDENCE_ID = re.compile(r"ev_[0-9a-f]{40}")
_INVALID_ID = "invalid_id"


@dataclass(frozen=True, slots=True)
class VerifiedEvidence:
    """A citation that matched its source at the time of the read."""

    evidence: EvidenceRef
    source: CitedSource


@dataclass(frozen=True, slots=True)
class EvidencePage:
    """Some citations of a patient, and whether more come after the last one."""

    items: tuple[EvidenceRef, ...]
    has_more: bool


@dataclass(frozen=True, slots=True)
class DocumentContent:
    """The original bytes, already checked against the recorded hash."""

    version: DocumentVersion
    content: bytes = field(repr=False)


class ReadEvidenceUseCase:
    """Return a citation after checking it again against its page, record or policy."""

    def __init__(
        self,
        repository: DocumentRepository,
        records: RecordCitationPort,
        policies: PolicyCitationPort,
        reader: AuditedReader,
    ) -> None:
        self._repository = repository
        self._records = records
        self._policies = policies
        self._reader = reader

    def execute(
        self, actor: ActorContext, evidence_id: str, *, run_id: str | None = None
    ) -> VerifiedEvidence:
        known_form = _EVIDENCE_ID.fullmatch(evidence_id) is not None

        def read() -> VerifiedEvidence:
            if not known_form:
                raise NotFoundError
            return first_visible(actor, lambda scope: self._read(scope, evidence_id))

        # An unexpected ID is text from the caller, so it stays out of the audit.
        resource = evidence_id if known_form else _INVALID_ID
        return self._reader.read(actor, AuditAction.READ_EVIDENCE, resource, read, run_id=run_id)

    def _read(self, scope: FhirScope, evidence_id: str) -> VerifiedEvidence:
        evidence = self._repository.get_evidence(scope, evidence_id)
        locator = evidence.locator
        if isinstance(locator, PageLocator):
            return VerifiedEvidence(evidence, self._read_page(scope, evidence))
        source = (
            self._records.read_cited(scope, locator)
            if isinstance(locator, FhirLocator)
            else self._policies.read_cited(locator)
        )
        return VerifiedEvidence(evidence, require_same_source(evidence, locator, source))

    def _read_page(self, scope: FhirScope, evidence: EvidenceRef) -> CitedSource:
        key = (scope, evidence.source_id, evidence.source_version)
        version = readable_version(self._repository, *key)
        locator = require_verified(evidence, version, self._repository.get_parsed(*key))
        return CitedSource(
            sha256=version.content_sha256,
            quote=locator.quote,
            recorded_at=version.recorded_at,
            effective_at=version.effective_at,
            supersedes=version.supersedes,
        )


class ListCaseEvidenceUseCase:
    """List the citations stored for the patient of a case, without their quotes.

    Nothing links a citation to one case before a run has a draft, so a patient with two cases
    gets the same list in both.
    """

    def __init__(self, repository: DocumentRepository, reader: AuditedReader) -> None:
        self._repository = repository
        self._reader = reader

    def execute(
        self, actor: ActorContext, case: SyntheticCase, after: str | None, limit: int
    ) -> EvidencePage:
        def read() -> EvidencePage:
            if case.tenant_id != actor.tenant_id:
                raise NotFoundError
            scope = FhirScope.for_actor(actor, case.patient_id)
            try:
                found = self._repository.list_evidence(scope, after, limit + 1)
            except (ValidationError, ValueError) as error:
                raise UpstreamDataError from error  # a stored citation cannot be read
            return EvidencePage(found[:limit], len(found) > limit)

        return self._reader.read(actor, AuditAction.LIST_EVIDENCE, case.case_id, read)


class ReadDocumentUseCase:
    """Return the original file of one document version."""

    def __init__(
        self, repository: DocumentRepository, objects: ObjectStorePort, reader: AuditedReader
    ) -> None:
        self._repository = repository
        self._objects = objects
        self._reader = reader

    def execute(
        self, actor: ActorContext, document_id: str, version_id: str, *, run_id: str | None = None
    ) -> DocumentContent:
        known_form = is_domain_id(document_id) and is_domain_id(version_id)

        def read() -> DocumentContent:
            if not known_form:
                raise NotFoundError
            return first_visible(actor, lambda scope: self._read(scope, document_id, version_id))

        resource = audit_reference(document_id, version_id) if known_form else _INVALID_ID
        return self._reader.read(actor, AuditAction.READ_DOCUMENT, resource, read, run_id=run_id)

    def _read(self, scope: FhirScope, document_id: str, version_id: str) -> DocumentContent:
        version = readable_version(self._repository, scope, document_id, version_id)
        try:
            return DocumentContent(version, self._objects.read(version))
        except NotFoundError:
            raise UpstreamDataError("The stored document has no content.") from None
