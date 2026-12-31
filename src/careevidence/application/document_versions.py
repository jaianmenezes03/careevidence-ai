"""List the versions of a document and compare two of them, for an assigned patient."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from careevidence.application.audit import AuditedReader, audit_reference
from careevidence.application.scopes import first_visible, is_domain_id, readable_version
from careevidence.domain.audit import AuditAction
from careevidence.domain.documents import (
    CITABLE_STATES,
    DocumentVersion,
    ParsedDocument,
    version_as_of,
)
from careevidence.domain.entities import ActorContext
from careevidence.domain.errors import NotFoundError
from careevidence.domain.fhir import FhirScope
from careevidence.domain.ports import ClockPort, DocumentRepository
from careevidence.evidence.comparison import Comparison, compare_documents

_INVALID_ID = "invalid_id"


@dataclass(frozen=True, slots=True)
class VersionHistory:
    """The readable versions, oldest first.

    ``in_force`` is None when the document was withdrawn, and also when its version in force
    cannot be read. An older version is never offered as the current one.
    """

    versions: tuple[DocumentVersion, ...]
    in_force: str | None
    withdrawn_at: datetime | None


@dataclass(frozen=True, slots=True)
class VersionComparison:
    """With different parsers, a change can come from the reading and not from the document."""

    before: DocumentVersion
    after: DocumentVersion
    same_parser: bool
    result: Comparison


class ListDocumentVersionsUseCase:
    """Return the history of a document. One without a readable version is like a missing one."""

    def __init__(
        self, repository: DocumentRepository, reader: AuditedReader, clock: ClockPort
    ) -> None:
        self._repository = repository
        self._reader = reader
        self._clock = clock

    def execute(
        self, actor: ActorContext, document_id: str, *, run_id: str | None = None
    ) -> VersionHistory:
        known_form = is_domain_id(document_id)

        def read() -> VersionHistory:
            if not known_form:
                raise NotFoundError
            return first_visible(actor, lambda scope: self._read(scope, document_id))

        resource = document_id if known_form else _INVALID_ID
        return self._reader.read(actor, AuditAction.LIST_VERSIONS, resource, read, run_id=run_id)

    def _read(self, scope: FhirScope, document_id: str) -> VersionHistory:
        stored = self._repository.list_versions(scope, document_id)
        readable = tuple(
            version
            for version in stored
            if self._repository.get_state(scope, document_id, version.version_id) in CITABLE_STATES
        )
        if not readable:
            raise NotFoundError
        withdrawn_at = self._repository.get_tombstone(scope, document_id)
        current = version_as_of(stored, self._clock.now_utc(), tombstoned_at=withdrawn_at)
        return VersionHistory(
            versions=readable,
            in_force=current.version_id if current in readable and current else None,
            withdrawn_at=withdrawn_at,
        )


class CompareVersionsUseCase:
    """Compare two readable versions of the same document."""

    def __init__(self, repository: DocumentRepository, reader: AuditedReader) -> None:
        self._repository = repository
        self._reader = reader

    def execute(
        self,
        actor: ActorContext,
        document_id: str,
        before: str,
        after: str,
        *,
        run_id: str | None = None,
    ) -> VersionComparison:
        ids = (document_id, before, after)
        known_form = all(map(is_domain_id, ids))

        def read() -> tuple[_Side, _Side]:
            if not known_form:
                raise NotFoundError
            return first_visible(
                actor,
                lambda scope: (
                    self._side(scope, document_id, before),
                    self._side(scope, document_id, after),
                ),
            )

        resource = audit_reference(*ids) if known_form else _INVALID_ID
        old, new = self._reader.read(
            actor, AuditAction.COMPARE_VERSIONS, resource, read, run_id=run_id
        )
        # After the audit, so a comparison refused for its size is recorded too.
        return VersionComparison(
            before=old.version,
            after=new.version,
            same_parser=old.parsed.parser_version == new.parsed.parser_version,
            result=compare_documents(old.parsed, new.parsed),
        )

    def _side(self, scope: FhirScope, document_id: str, version_id: str) -> _Side:
        version = readable_version(self._repository, scope, document_id, version_id)
        return _Side(version, self._repository.get_parsed(scope, document_id, version_id))


@dataclass(frozen=True, slots=True)
class _Side:
    version: DocumentVersion
    parsed: ParsedDocument
