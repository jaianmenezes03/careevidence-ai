"""Policy applicability: the draft works with the policy that governs the case.

``temporal.validity`` says whether a revision was in force. This metric says whether it is a
revision of the right policy, which a valid date alone cannot show. The rules are in ADR-036.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from careevidence.domain.dataset import DatasetSplit, OracleCase
from careevidence.domain.validation import require
from careevidence.evaluation.contracts import (
    CandidateExecution,
    Draft,
    ExecutionStatus,
    Finding,
    MetricResult,
    PolicyLocation,
    ResultStatus,
    Task,
)
from careevidence.evaluation.scorers.outcomes import (
    CANDIDATE_FAILED,
    OUTPUT_NOT_PARSED,
    NoScore,
    Score,
    Scorer,
)

_APPLICABILITY = Scorer("temporal.policy_applicability", {})
_NO_POLICY_USED = NoScore(ResultStatus.NOT_APPLICABLE, "no_policy_used")
_MAX_ITEM_ID = 200


@dataclass(frozen=True, slots=True)
class GoverningPolicy:
    """The only policy that decides one case, also when none of its revisions is in force."""

    case_id: str
    split: DatasetSplit
    policy_id: str

    @classmethod
    def from_oracle(cls, case: OracleCase) -> GoverningPolicy:
        return cls(case.case_id, case.split, case.policy_id)


def score_policy(execution: CandidateExecution, label: GoverningPolicy) -> MetricResult:
    """Score the claimed policy and every cited policy section together."""
    require(
        (execution.case_id, execution.split) == (label.case_id, label.split),
        "The label belongs to another case or split.",
    )
    return _APPLICABILITY.score_case(execution, _outcome(execution, label.policy_id))


def _outcome(execution: CandidateExecution, governing: str) -> Score | NoScore:
    if execution.status is ExecutionStatus.FAILED:
        return CANDIDATE_FAILED
    if execution.task is Task.DRAFT and execution.draft is None:
        return OUTPUT_NOT_PARSED
    checks = list(_checks(execution.draft, governing)) if execution.draft else []
    if not checks:
        return _NO_POLICY_USED
    findings = [
        Finding(reason_code=reason, item_id=item_id[:_MAX_ITEM_ID])
        for item_id, reason in checks
        if reason is not None
    ]
    return Score.ratio(len(checks) - len(findings), len(checks), findings)


def _checks(draft: Draft, governing: str) -> Iterator[tuple[str, str | None]]:
    # An answer always claims a policy. If it could stay silent, silence would avoid the check.
    if draft.answers or draft.policy_id is not None or draft.policy_revision is not None:
        yield f"claim/{draft.policy_id or 'none'}", _claim_error(draft, governing)
    for citation in draft.citations:
        location = citation.location
        if isinstance(location, PolicyLocation):
            error = None if location.policy_id == governing else "wrong_policy"
            yield f"citation/{citation.evidence_id}", error


def _claim_error(draft: Draft, governing: str) -> str | None:
    if draft.policy_id is None:
        return "policy_not_named"
    if draft.policy_id != governing:
        return "wrong_policy"
    return "revision_not_named" if draft.answers and draft.policy_revision is None else None
