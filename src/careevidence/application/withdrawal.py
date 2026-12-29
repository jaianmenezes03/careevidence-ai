"""Withdraw the documents that a source no longer lists (H2 T10, ADR-004)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from careevidence.domain.errors import DeletionFuseError
from careevidence.domain.fhir import FhirScope
from careevidence.domain.ports import DocumentRepository
from careevidence.domain.validation import require_aware, require_domain_id
from careevidence.telemetry.logging import get_logger

MIN_KEPT_SHARE = 0.5

_log = get_logger("careevidence.ingestion")


@dataclass(frozen=True, slots=True)
class SourceListing:
    """Every document the source has for one patient, at the moment it was read.

    A read that failed or stopped half way is not a listing.
    """

    document_ids: frozenset[str]
    read_at: datetime

    def __post_init__(self) -> None:
        for document_id in self.document_ids:
            require_domain_id(document_id)
        require_aware(self.read_at, "read_at")


@dataclass(frozen=True, slots=True)
class WithdrawalResult:
    """``returned`` lists withdrawn documents that the source shows again. They stay withdrawn."""

    withdrawn: tuple[str, ...]
    returned: tuple[str, ...]


class WithdrawMissingDocumentsUseCase:
    """Compare a listing with the stored documents of the patient."""

    def __init__(self, repository: DocumentRepository) -> None:
        self._repository = repository

    def execute(self, scope: FhirScope, listing: SourceListing) -> WithdrawalResult:
        """Withdraw what is missing, or raise ``DeletionFuseError`` before the first change.

        Each document is withdrawn on its own. A run that stopped half way can be repeated.
        """
        # A document recorded after the reading could not be in it, so its absence says nothing.
        known = [
            document
            for document in self._repository.list_documents(scope)
            if document.last_recorded_at <= listing.read_at
        ]
        current = {d.document_id for d in known if d.tombstoned_at is None}
        returned = {
            d.document_id
            for d in known
            if d.tombstoned_at is not None and d.tombstoned_at < listing.read_at
        } & listing.document_ids
        missing = sorted(current - listing.document_ids)
        self._check_fuse(len(current), len(missing))
        for document_id in missing:
            self._repository.tombstone(scope, document_id, listing.read_at)
            _log.info("document_withdrawn", document_id=document_id)
        for document_id in sorted(returned):
            _log.warning("withdrawn_document_listed_again", document_id=document_id)
        return WithdrawalResult(tuple(missing), tuple(sorted(returned)))

    def _check_fuse(self, current: int, missing: int) -> None:
        """Count the known documents that are still listed, so unknown IDs cannot hide a loss."""
        if missing and current - missing < MIN_KEPT_SHARE * current:
            _log.error("deletion_fuse_blown", current=current, missing=missing)
            raise DeletionFuseError
