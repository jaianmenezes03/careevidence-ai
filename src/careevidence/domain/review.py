"""Run transitions, the human review of a draft and its export (ADR-034)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from types import MappingProxyType

from careevidence.domain.draft import DocumentationDraft, acceptance_blockers
from careevidence.domain.entities import ReviewDecision, RunStatus
from careevidence.domain.errors import CareEvidenceError
from careevidence.domain.validation import (
    require,
    require_aware,
    require_domain_id,
    require_sha256,
)

REVIEW_PERIOD = timedelta(hours=72)
MAX_CORRECTION_ROUNDS = 3
SYNTHETIC_NOTICE = (
    "Synthetic data only. This is a reviewed documentation draft. It is not a payer approval, "
    "a coverage decision or clinical advice."
)

RUN_TRANSITIONS = MappingProxyType(
    {
        RunStatus.QUEUED: frozenset({RunStatus.RUNNING, RunStatus.CANCELLED, RunStatus.FAILED}),
        RunStatus.RUNNING: frozenset(
            {RunStatus.AWAITING_REVIEW, RunStatus.CANCELLED, RunStatus.FAILED}
        ),
        RunStatus.AWAITING_REVIEW: frozenset(
            {
                RunStatus.RUNNING,  # a correction
                RunStatus.FINALIZED,
                RunStatus.REJECTED,
                RunStatus.CANCELLED,
                RunStatus.FAILED,  # the review expired
            }
        ),
        RunStatus.FINALIZED: frozenset(),
        RunStatus.REJECTED: frozenset(),
        RunStatus.CANCELLED: frozenset(),
        RunStatus.FAILED: frozenset(),
    }
)

STATUS_AFTER = MappingProxyType(
    {
        ReviewDecision.ACCEPT_DRAFT: RunStatus.FINALIZED,
        ReviewDecision.REQUEST_CORRECTION: RunStatus.RUNNING,
        ReviewDecision.REJECT_DRAFT: RunStatus.REJECTED,
    }
)


class InvalidTransitionError(CareEvidenceError):
    """Raised when a run cannot go from its current status to the one asked for."""

    def __init__(self) -> None:
        super().__init__("The run cannot change to this status.", code="invalid_transition")


class ReviewRefusal(StrEnum):
    """Why a review was refused. Safe to log and to return."""

    NOT_AWAITING_REVIEW = "not_awaiting_review"
    STALE_DRAFT = "stale_draft"
    EXPIRED = "expired"
    BLOCKED = "blocked"
    UNKNOWN_REQUIREMENT = "unknown_requirement"
    TOO_MANY_CORRECTIONS = "too_many_corrections"


class ReviewRefusedError(CareEvidenceError):
    """Raised when a decision does not fit the current draft. Nothing changes."""

    def __init__(self, reason: ReviewRefusal) -> None:
        super().__init__(f"The review was refused: {reason}.", code="review_refused")
        self.reason = reason


def require_transition(current: RunStatus, target: RunStatus) -> None:
    if target not in RUN_TRANSITIONS[current]:
        raise InvalidTransitionError


class CorrectionReason(StrEnum):
    WRONG_STATUS = "WRONG_STATUS"
    WRONG_CITATION = "WRONG_CITATION"
    SOURCE_NOT_CONSIDERED = "SOURCE_NOT_CONSIDERED"
    WRONG_SUMMARY = "WRONG_SUMMARY"


@dataclass(frozen=True, slots=True)
class Correction:
    """What the reviewer wants checked again. The note is data, never an instruction."""

    requirement_id: str
    reason: CorrectionReason
    note: str = field(repr=False)

    def __post_init__(self) -> None:
        require(
            bool(self.requirement_id.strip() and self.note.strip()), "A correction needs a note."
        )


@dataclass(frozen=True, slots=True)
class DraftReview:
    """One decision about one exact draft."""

    review_id: str
    run_id: str
    draft_revision: int
    draft_sha256: str
    decision: ReviewDecision
    reviewer_id: str
    decided_at: datetime
    corrections: tuple[Correction, ...] = ()
    rejection_reason: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        for value in (self.review_id, self.run_id, self.reviewer_id):
            require_domain_id(value)
        require_sha256(self.draft_sha256)
        require_aware(self.decided_at, "decided_at")
        require(
            bool(self.corrections) == (self.decision is ReviewDecision.REQUEST_CORRECTION),
            "Only a correction request has corrections, and it needs one.",
        )
        has_reason = self.rejection_reason is not None and bool(self.rejection_reason.strip())
        require(
            (self.rejection_reason is not None) == has_reason
            and has_reason == (self.decision is ReviewDecision.REJECT_DRAFT),
            "Only a rejection has a reason, and it needs one.",
        )

    def names(self, draft: DocumentationDraft) -> bool:
        """Whether this decision is about exactly this draft."""
        return (self.run_id, self.draft_revision, self.draft_sha256) == (
            draft.run_id,
            draft.revision,
            draft.sha256,
        )


@dataclass(frozen=True, slots=True)
class PendingReview:
    """The draft that waits for a person, with the state of its run."""

    draft: DocumentationDraft
    run_status: RunStatus
    opened_at: datetime
    correction_rounds: int  # rounds already done

    def __post_init__(self) -> None:
        require_aware(self.opened_at, "opened_at")
        require(self.correction_rounds >= 0, "Correction rounds must not be negative.")

    def decide(self, review: DraftReview) -> RunStatus:
        """Return the next status of the run, or refuse the review.

        Permission is not checked here. The use case reads it again before this call.
        """
        refusal = self._refusal(review)
        if refusal is not None:
            raise ReviewRefusedError(refusal)
        target = STATUS_AFTER[review.decision]
        require_transition(self.run_status, target)
        return target

    def _refusal(self, review: DraftReview) -> ReviewRefusal | None:
        if self.run_status is not RunStatus.AWAITING_REVIEW:
            return ReviewRefusal.NOT_AWAITING_REVIEW
        if not review.names(self.draft):
            return ReviewRefusal.STALE_DRAFT
        if not self.opened_at <= review.decided_at < self.opened_at + REVIEW_PERIOD:
            return ReviewRefusal.EXPIRED
        if review.decision is ReviewDecision.ACCEPT_DRAFT and acceptance_blockers(self.draft):
            return ReviewRefusal.BLOCKED
        if review.decision is ReviewDecision.REQUEST_CORRECTION:
            known = {result.requirement_id for result in self.draft.requirements}
            if not {c.requirement_id for c in review.corrections} <= known:
                return ReviewRefusal.UNKNOWN_REQUIREMENT
            if self.correction_rounds >= MAX_CORRECTION_ROUNDS:
                return ReviewRefusal.TOO_MANY_CORRECTIONS
        return None


@dataclass(frozen=True, slots=True)
class DraftExport:
    """The accepted draft with the decision that accepted it. It exists for no other draft."""

    draft: DocumentationDraft
    review: DraftReview
    exported_at: datetime
    notice: str = field(default=SYNTHETIC_NOTICE, init=False)

    def __post_init__(self) -> None:
        require_aware(self.exported_at, "exported_at")
        require(
            self.review.decision is ReviewDecision.ACCEPT_DRAFT and self.review.names(self.draft),
            "Only the exact draft that was accepted can be exported.",
        )
        require(not acceptance_blockers(self.draft), "A blocked draft cannot be exported.")
        require(self.exported_at >= self.review.decided_at, "An export follows its review.")
