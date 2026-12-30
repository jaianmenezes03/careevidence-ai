"""Read one citation, or the original it points to, for an actor assigned to the patient.

A citation that is missing, belongs to someone else or comes from a document that is not usable
gives the same ``NotFoundError``. One that no longer matches its document is an
``UpstreamDataError``, which only a caller with access to the patient can see.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

from careevidence.application.audit import AuditedReader
from careevidence.domain.audit import AuditAction
from careevidence.domain.documents import DocumentState, DocumentVersion
from careevidence.domain.entities import ActorContext
from careevidence.domain.errors import NotFoundError, UpstreamDataError, ValidationError
from careevidence.domain.evidence import EvidenceRef, PageLocator
from careevidence.domain.fhir import FhirScope
from careevidence.domain.ports import DocumentRepository, ObjectStorePort
from careevidence.domain.validation import require_domain_id
from careevidence.evidence.verification import require_verified

_EVIDENCE_ID = re.compile(r"ev_[0-9a-f]{40}")
# Chunked and complete. A quarantined or unfinished document is not evidence of anything.
_READABLE = frozenset({DocumentState.UNEMBEDDED, DocumentState.READY})
_INVALID_ID = "invalid_id"
_MAX_REFERENCE = 128


@dataclass(frozen=True, slots=True)
class VerifiedEvidence:
    """A citation that matched its document at the time of the read."""

    evidence: EvidenceRef
    locator: PageLocator
    version: DocumentVersion


@dataclass(frozen=True, slots=True)
class DocumentContent:
    """The original bytes, already checked against the recorded hash."""

    version: DocumentVersion
    content: bytes = field(repr=False)


class ReadEvidenceUseCase:
    """Return a citation after checking it again. Only page citations can be checked yet."""

    def __init__(self, repository: DocumentRepository, reader: AuditedReader) -> None:
        self._repository = repository
        self._reader = reader

    def execute(self, actor: ActorContext, evidence_id: str) -> VerifiedEvidence:
        known_form = _EVIDENCE_ID.fullmatch(evidence_id) is not None

        def read() -> VerifiedEvidence:
            if not known_form:
                raise NotFoundError
            return _first_visible(actor, lambda scope: self._read(scope, evidence_id))

        # An unexpected ID is text from the caller, so it stays out of the audit.
        resource = evidence_id if known_form else _INVALID_ID
        return self._reader.read(actor, AuditAction.READ_EVIDENCE, resource, read)

    def _read(self, scope: FhirScope, evidence_id: str) -> VerifiedEvidence:
        evidence = self._repository.get_evidence(scope, evidence_id)
        if not isinstance(evidence.locator, PageLocator):
            raise NotFoundError
        key = (scope, evidence.source_id, evidence.source_version)
        version = _readable_version(self._repository, *key)
        locator = require_verified(evidence, version, self._repository.get_parsed(*key))
        return VerifiedEvidence(evidence, locator, version)


class ReadDocumentUseCase:
    """Return the original file of one document version."""

    def __init__(
        self, repository: DocumentRepository, objects: ObjectStorePort, reader: AuditedReader
    ) -> None:
        self._repository = repository
        self._objects = objects
        self._reader = reader

    def execute(self, actor: ActorContext, document_id: str, version_id: str) -> DocumentContent:
        known_form = _is_domain_id(document_id) and _is_domain_id(version_id)

        def read() -> DocumentContent:
            if not known_form:
                raise NotFoundError
            return _first_visible(actor, lambda scope: self._read(scope, document_id, version_id))

        resource = _reference(document_id, version_id) if known_form else _INVALID_ID
        return self._reader.read(actor, AuditAction.READ_DOCUMENT, resource, read)

    def _read(self, scope: FhirScope, document_id: str, version_id: str) -> DocumentContent:
        version = _readable_version(self._repository, scope, document_id, version_id)
        try:
            return DocumentContent(version, self._objects.read(version))
        except NotFoundError:
            raise UpstreamDataError("The stored document has no content.") from None


def _first_visible[T](actor: ActorContext, read: Callable[[FhirScope], T]) -> T:
    """Try each assigned patient, because the address of a citation does not name one."""
    for scope in _scopes(actor):
        try:
            return read(scope)
        except NotFoundError:
            continue
        except (ValidationError, ValueError) as error:
            # The IDs were checked before, so the stored record is what cannot be read.
            raise UpstreamDataError from error
    raise NotFoundError


def _scopes(actor: ActorContext) -> Iterator[FhirScope]:
    if _is_domain_id(actor.tenant_id):
        for patient_id in sorted(filter(_is_domain_id, actor.assigned_patient_ids)):
            yield FhirScope.for_actor(actor, patient_id)


def _readable_version(
    repository: DocumentRepository, scope: FhirScope, document_id: str, version_id: str
) -> DocumentVersion:
    """A withdrawn document stays readable, because older citations must still resolve."""
    if repository.get_state(scope, document_id, version_id) not in _READABLE:
        raise NotFoundError
    return repository.get_version(scope, document_id, version_id)


def _is_domain_id(value: str) -> bool:
    try:
        require_domain_id(value)
    except ValidationError:
        return False
    return True


def _reference(document_id: str, version_id: str) -> str:
    """Name a version in the audit. Two IDs of the maximum length do not fit, so they are hashed."""
    reference = f"{document_id}/{version_id}"
    if len(reference) <= _MAX_REFERENCE:
        return reference
    return f"sha256:{hashlib.sha256(reference.encode()).hexdigest()}"
