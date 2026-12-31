"""Documentation draft that a person reviews: results, blockers and content hash (ADR-034)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum

from careevidence.domain.entities import RequirementStatus
from careevidence.domain.evidence import EvidenceRef
from careevidence.domain.validation import require, require_aware, require_domain_id

MIN_CONTRADICTION_SOURCES = 2


class UnverifiedReason(StrEnum):
    """Why nobody can say yet whether the evidence exists."""

    SOURCE_FAILED = "source_failed"
    SOURCE_NOT_SEARCHED = "source_not_searched"
    CITATION_REFUSED = "citation_refused"
    MALFORMED_PROPOSAL = "malformed_proposal"
    BUDGET_EXHAUSTED = "budget_exhausted"
    UNRESOLVED_CLAIMS = "unresolved_claims"


@dataclass(frozen=True, slots=True)
class CitationChecks:
    """What the verifier found for the citations of one requirement, taken together."""

    locator_valid: bool
    scope_valid: bool
    applicability_valid: bool
    supported: bool | None = None  # None when nobody checked the meaning

    @property
    def passed(self) -> bool:
        hard = self.locator_valid and self.scope_valid and self.applicability_valid
        return hard and self.supported is not False


@dataclass(frozen=True, slots=True)
class RequirementResult:
    """Status of one requirement, with what supports it.

    Only ``UNVERIFIED`` has a reason. A failed or incomplete search is ``UNVERIFIED``, because
    ``MISSING`` says that every source was searched and had nothing.
    """

    requirement_id: str
    status: RequirementStatus
    summary: str = field(repr=False)
    evidence: tuple[EvidenceRef, ...] = ()
    checks: CitationChecks | None = None
    unverified_reason: UnverifiedReason | None = None

    def __post_init__(self) -> None:
        require(
            bool(self.requirement_id.strip() and self.summary.strip()),
            "A requirement result needs an ID and a summary.",
        )
        require(len(set(self.evidence_ids)) == len(self.evidence), "Evidence must not be repeated.")
        require(
            bool(self.evidence) == (self.checks is not None),
            "Citations need checks, and checks need citations.",
        )
        require(
            (self.status is RequirementStatus.UNVERIFIED) == (self.unverified_reason is not None),
            "An unverified requirement needs a reason, and no other status has one.",
        )
        if self.status is RequirementStatus.MISSING:
            require(not self.evidence, "A missing requirement has no evidence.")
        if self.status is RequirementStatus.PRESENT:
            require(self._is_supported, "A present requirement needs evidence that passed.")
        if self.status is RequirementStatus.CONTRADICTORY:
            require(self._is_supported, "A contradiction needs evidence that passed.")
            require(
                len({ref.source_id for ref in self.evidence}) >= MIN_CONTRADICTION_SOURCES,
                "A contradiction needs evidence from two sources.",
            )

    @property
    def evidence_ids(self) -> tuple[str, ...]:
        return tuple(ref.evidence_id for ref in self.evidence)

    @property
    def _is_supported(self) -> bool:
        return self.checks is not None and self.checks.passed


@dataclass(frozen=True, slots=True)
class AppliedPolicy:
    """The policy revision in force at ``as_of``."""

    policy_id: str
    revision: str

    def __post_init__(self) -> None:
        require(bool(self.policy_id and self.revision), "The applied policy is incomplete.")


@dataclass(frozen=True, slots=True)
class DocumentationDraft:
    """One immutable revision of a draft. A correction creates the next one.

    Without a policy in force there is nothing to check, so the draft abstains.
    """

    tenant_id: str
    patient_id: str
    case_id: str
    run_id: str
    revision: int
    as_of: datetime
    configuration_id: str
    policy: AppliedPolicy | None
    requirements: tuple[RequirementResult, ...]

    def __post_init__(self) -> None:
        for value in (self.tenant_id, self.patient_id, self.case_id, self.run_id):
            require_domain_id(value)
        require(self.revision >= 1, "Draft revisions start at 1.")
        require_aware(self.as_of, "as_of")
        require(bool(self.configuration_id), "The configuration of the draft is mandatory.")
        require(
            bool(self.requirements) == (self.policy is not None),
            "A draft has requirements only when a policy applies.",
        )
        names = [result.requirement_id for result in self.requirements]
        require(len(names) == len(set(names)), "Requirement IDs must be unique.")
        require(
            all(
                (ref.tenant_id, ref.patient_id) == (self.tenant_id, self.patient_id)
                for result in self.requirements
                for ref in result.evidence
            ),
            "Evidence belongs to another tenant or patient.",
        )

    @property
    def abstained(self) -> bool:
        return self.policy is None

    @property
    def sha256(self) -> str:
        """Hash of the whole content. An approval names it, so it covers every field."""
        policy = [self.policy.policy_id, self.policy.revision] if self.policy else None
        material = [
            "draft.v1",
            self.tenant_id,
            self.patient_id,
            self.case_id,
            self.run_id,
            self.revision,
            self.as_of.astimezone(UTC).isoformat(),
            self.configuration_id,
            policy,
            [_result_identity(result) for result in self.requirements],
        ]
        canonical = json.dumps(material, separators=(",", ":"), ensure_ascii=True)
        return hashlib.sha256(canonical.encode()).hexdigest()


def _result_identity(result: RequirementResult) -> list[object]:
    checks = result.checks
    return [
        result.requirement_id,
        result.status.value,
        result.summary,
        list(result.evidence_ids),  # each ID already covers the source and the location
        [checks.locator_valid, checks.scope_valid, checks.applicability_valid, checks.supported]
        if checks
        else None,
        result.unverified_reason.value if result.unverified_reason else None,
    ]


class BlockerReason(StrEnum):
    """Why a draft cannot be accepted as it is."""

    NO_APPLICABLE_POLICY = "no_applicable_policy"
    EVIDENCE_MISSING = "evidence_missing"
    SOURCES_DISAGREE = "sources_disagree"
    NOT_VERIFIED = "not_verified"


@dataclass(frozen=True, slots=True)
class Blocker:
    """One reason. Without a requirement ID it is about the whole draft."""

    reason: BlockerReason
    requirement_id: str | None = None


_BLOCKED_BY = {
    RequirementStatus.MISSING: BlockerReason.EVIDENCE_MISSING,
    RequirementStatus.CONTRADICTORY: BlockerReason.SOURCES_DISAGREE,
    RequirementStatus.UNVERIFIED: BlockerReason.NOT_VERIFIED,
}


def acceptance_blockers(draft: DocumentationDraft) -> tuple[Blocker, ...]:
    """List what stops an acceptance, in the order of the requirements."""
    if draft.abstained:
        return (Blocker(BlockerReason.NO_APPLICABLE_POLICY),)
    return tuple(
        Blocker(_BLOCKED_BY[result.status], result.requirement_id)
        for result in draft.requirements
        if result.status is not RequirementStatus.PRESENT
    )
