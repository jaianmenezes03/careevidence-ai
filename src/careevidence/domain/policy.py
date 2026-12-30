"""Fictional administrative policy revisions with half-open effective intervals."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from itertools import pairwise

from careevidence.domain.validation import require, require_aware


class EvidenceKind(StrEnum):
    """Kinds of administrative evidence a fictional policy can ask for."""

    REFERRAL = "referral"
    CLINICAL_NOTE = "clinical_note"
    DIAGNOSTIC_REPORT = "diagnostic_report"
    ORDER_FORM = "order_form"
    COVERAGE_RECORD = "coverage_record"
    QUESTIONNAIRE = "questionnaire"


@dataclass(frozen=True, slots=True)
class PolicyRequirement:
    """One typed documentation requirement."""

    requirement_id: str
    description: str
    evidence_kind: EvidenceKind
    signature_required: bool = False
    max_age_days: int | None = None

    def __post_init__(self) -> None:
        require(bool(self.requirement_id and self.description), "Requirement text is mandatory.")
        require(self.max_age_days is None or self.max_age_days > 0, "max_age_days must be > 0.")


@dataclass(frozen=True, slots=True)
class PolicyRevision:
    """Policy revision effective in ``[effective_from, effective_to)``."""

    revision: str
    effective_from: datetime | None
    effective_to: datetime | None
    requirements: tuple[PolicyRequirement, ...]

    def __post_init__(self) -> None:
        require(bool(self.revision), "Policy revision name is mandatory.")
        if self.effective_from is not None:
            require_aware(self.effective_from, "effective_from")
        if self.effective_to is not None:
            require_aware(self.effective_to, "effective_to")
            require(
                self.effective_from is not None and self.effective_from < self.effective_to,
                "Policy interval must have a start before its end.",
            )
        ids = [r.requirement_id for r in self.requirements]
        require(bool(ids) and len(ids) == len(set(ids)), "Requirement IDs must be unique.")

    def is_effective_at(self, as_of: datetime) -> bool:
        if self.effective_from is None:
            return False
        return self.effective_from <= as_of and (
            self.effective_to is None or as_of < self.effective_to
        )


@dataclass(frozen=True, slots=True)
class PolicyFamily:
    """All revisions of one fictional policy; dated revisions never overlap."""

    policy_id: str
    title: str
    revisions: tuple[PolicyRevision, ...]

    def __post_init__(self) -> None:
        names = [r.revision for r in self.revisions]
        require(bool(names) and len(names) == len(set(names)), "Policy revision names must differ.")
        dated = [
            (r.effective_from, r.effective_to)
            for r in self.revisions
            if r.effective_from is not None
        ]
        dated.sort(key=lambda interval: interval[0])
        for (_, end), (next_start, _) in pairwise(dated):
            require(end is not None and end <= next_start, "Policy revisions overlap.")

    @property
    def undated_revisions(self) -> tuple[PolicyRevision, ...]:
        """Revisions with an unknown effective date, which never resolve automatically."""
        return tuple(r for r in self.revisions if r.effective_from is None)

    def resolve(self, as_of: datetime) -> PolicyRevision | None:
        """Return the single revision effective at ``as_of``, or None."""
        require_aware(as_of, "as_of")
        return next((r for r in self.revisions if r.is_effective_at(as_of)), None)


def requirement_sha256(
    policy_id: str, revision: PolicyRevision, requirement: PolicyRequirement
) -> str:
    """Hash one requirement of one revision, which is the section that a citation names.

    Whoever cites a policy uses this hash, so any change of the text, the rule or the dates
    makes the older citation fail its check.
    """
    material = [
        policy_id,
        revision.revision,
        *(None if at is None else at.astimezone(UTC).isoformat() for at in _interval(revision)),
        requirement.requirement_id,
        requirement.description,
        requirement.evidence_kind.value,
        requirement.signature_required,
        requirement.max_age_days,
    ]
    canonical = json.dumps(material, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _interval(revision: PolicyRevision) -> tuple[datetime | None, datetime | None]:
    return revision.effective_from, revision.effective_to
