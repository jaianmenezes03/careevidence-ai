"""Ingest everything a source lists for one patient (H2 T10, ADR-004)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from careevidence.application.ingestion import IngestDocumentUseCase
from careevidence.application.withdrawal import SourceListing, WithdrawMissingDocumentsUseCase
from careevidence.domain.documents import DocumentState, DocumentVersion
from careevidence.domain.errors import QuarantineError, QuarantineReason
from careevidence.domain.fhir import FhirScope


@dataclass(frozen=True, slots=True)
class DocumentOutcome:
    """Where one version ended. ``state`` is empty when the file was refused before storage."""

    document_id: str
    version_id: str
    state: DocumentState | None
    reason: QuarantineReason | None = None
    coverage: float | None = None

    @property
    def needs_attention(self) -> bool:
        return self.state not in (DocumentState.UNEMBEDDED, DocumentState.READY)


@dataclass(frozen=True, slots=True)
class SourceIngestionResult:
    """``returned`` documents were withdrawn before, so they are not ingested again."""

    outcomes: tuple[DocumentOutcome, ...]
    withdrawn: tuple[str, ...]
    returned: tuple[str, ...]


class IngestSourceUseCase:
    """Withdraw what left the source, then ingest what it lists."""

    def __init__(
        self, ingest: IngestDocumentUseCase, withdraw: WithdrawMissingDocumentsUseCase
    ) -> None:
        self._ingest = ingest
        self._withdraw = withdraw

    def execute(
        self,
        scope: FhirScope,
        documents: Sequence[tuple[DocumentVersion, bytes]],
        read_at: datetime,
    ) -> SourceIngestionResult:
        """Take the complete listing of the patient, each version after the one it supersedes.

        The withdrawal comes first, so a listing that is not believed ingests nothing either. A
        bad file does not stop the others. An outage does, and a repeated run continues.
        """
        listed = frozenset(version.document_id for version, _ in documents)
        withdrawal = self._withdraw.execute(scope, SourceListing(listed, read_at))
        outcomes = tuple(
            self._outcome(scope, version, content)
            for version, content in documents
            if version.document_id not in withdrawal.returned
        )
        return SourceIngestionResult(outcomes, withdrawal.withdrawn, withdrawal.returned)

    def _outcome(
        self, scope: FhirScope, version: DocumentVersion, content: bytes
    ) -> DocumentOutcome:
        key = (version.document_id, version.version_id)
        try:
            result = self._ingest.execute(scope, version, content)
        except QuarantineError as error:
            return DocumentOutcome(*key, state=None, reason=error.reason)
        return DocumentOutcome(*key, result.state, result.reason, result.coverage)
