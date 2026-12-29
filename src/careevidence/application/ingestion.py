"""The steps that turn an original file into chunks (H2 T10, ADR-004).

Each step reads what is stored, does only what is missing and commits on its own. A run that
stopped anywhere is repeated from the start, and the finished steps write nothing. T20 calls the
same steps as workflow activities, so nothing here knows about Temporal.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from careevidence.domain.documents import (
    DocumentState,
    DocumentVersion,
    ParentChunk,
    ParsedDocument,
)
from careevidence.domain.errors import NotFoundError, QuarantineError, QuarantineReason
from careevidence.domain.fhir import FhirScope
from careevidence.domain.ports import (
    DocumentIntakePort,
    DocumentParserPort,
    DocumentRepository,
    ObjectStorePort,
)
from careevidence.telemetry.logging import get_logger

MIN_TEXT_COVERAGE = 0.8

_log = get_logger("careevidence.ingestion")

type Splitter = Callable[[DocumentVersion, ParsedDocument], tuple[ParentChunk, ...]]


@dataclass(frozen=True, slots=True)
class StepResult:
    """State after a step. ``coverage`` is set only by the step that measured it."""

    state: DocumentState
    reason: QuarantineReason | None = None
    coverage: float | None = None


@dataclass(frozen=True, slots=True)
class IngestionResult:
    """``same_content`` lists other documents of the same patient with the same bytes."""

    state: DocumentState
    reason: QuarantineReason | None
    coverage: float | None
    same_content: tuple[str, ...]


class IngestDocumentUseCase:
    """Ingest one document version of one patient."""

    def __init__(
        self,
        repository: DocumentRepository,
        objects: ObjectStorePort,
        intake: DocumentIntakePort,
        parser: DocumentParserPort,
        split: Splitter,
    ) -> None:
        self._repository = repository
        self._objects = objects
        self._intake = intake
        self._parser = parser
        self._split = split

    def execute(
        self, scope: FhirScope, version: DocumentVersion, content: bytes
    ) -> IngestionResult:
        same_content = self.receive(scope, version, content)
        result = self.parse(scope, version.document_id, version.version_id)
        if result.state is DocumentState.INCOMPLETE:
            result = self.chunk(scope, version.document_id, version.version_id)
        return IngestionResult(result.state, result.reason, result.coverage, same_content)

    def receive(
        self, scope: FhirScope, version: DocumentVersion, content: bytes
    ) -> tuple[str, ...]:
        """Store the original and register its version.

        A file from an unknown source, too large or different from its description leaves no trace
        and raises ``QuarantineError``. The object is written first, because the event of the
        version may start a workflow that reads it at once.
        """
        if not scope.owns(version.tenant_id, version.patient_id):
            raise NotFoundError
        self._intake.check_received(content, version)
        self._objects.put(version, content)
        self._repository.add_version(scope, version)
        return self._repository.find_same_content(scope, version)

    def parse(self, scope: FhirScope, document_id: str, version_id: str) -> StepResult:
        """Inspect and parse the original. A dangerous or unreadable file ends as ``FAILED``."""
        key = (scope, document_id, version_id)
        state = self._repository.get_state(*key)
        if state is not DocumentState.INCOMPLETE or self._is_parsed(*key):
            return self._stored_result(*key, state)
        version = self._repository.get_version(*key)
        content = self._objects.read(version)
        try:
            page_count = self._intake.inspect(content, version)
            parsed = self._parser.parse(content, version.media_type)
            if {page.number for page in parsed.pages} != set(range(1, page_count + 1)):
                raise QuarantineError(QuarantineReason.PARSER_OUTPUT_INVALID)
        except QuarantineError as error:
            return self._quarantine(*key, error)
        self._repository.save_parsed(*key, parsed)
        return StepResult(state)

    def chunk(self, scope: FhirScope, document_id: str, version_id: str) -> StepResult:
        """Split the parsed text. Too little of it leaves the document ``INCOMPLETE``."""
        key = (scope, document_id, version_id)
        state = self._repository.get_state(*key)
        if state is not DocumentState.INCOMPLETE:
            return self._stored_result(*key, state)
        coverage = None
        if not self._repository.get_chunks(*key):
            version = self._repository.get_version(*key)
            parsed = self._repository.get_parsed(*key)
            try:
                coverage = self._intake.text_coverage(self._objects.read(version), parsed)
            except QuarantineError as error:
                return self._quarantine(*key, error)
            if coverage < MIN_TEXT_COVERAGE:
                _log.warning(
                    "document_text_coverage_low",
                    document_id=document_id,
                    version_id=version_id,
                    coverage=round(coverage, 4),
                )
                return StepResult(state, coverage=coverage)
            self._repository.save_chunks(*key, self._split(version, parsed))
        self._repository.set_state(*key, DocumentState.UNEMBEDDED)
        return StepResult(DocumentState.UNEMBEDDED, coverage=coverage)

    def _stored_result(
        self, scope: FhirScope, document_id: str, version_id: str, state: DocumentState
    ) -> StepResult:
        reason = self._repository.get_failure_reason(scope, document_id, version_id)
        return StepResult(state, reason=reason)

    def _is_parsed(self, scope: FhirScope, document_id: str, version_id: str) -> bool:
        try:
            self._repository.get_parsed(scope, document_id, version_id)
        except NotFoundError:
            return False
        return True

    def _quarantine(
        self, scope: FhirScope, document_id: str, version_id: str, error: QuarantineError
    ) -> StepResult:
        self._repository.set_state(
            scope, document_id, version_id, DocumentState.FAILED, error.reason
        )
        _log.warning(
            "document_quarantined",
            document_id=document_id,
            version_id=version_id,
            reason=error.reason.value,
        )
        return StepResult(DocumentState.FAILED, reason=error.reason)
