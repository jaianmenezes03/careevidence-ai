"""Macro and micro F1 of requirement statuses, and recall of MISSING, over a set of cases.

The counting rules for omitted, conflicting and unknown claims are in ADR-036.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from careevidence.domain.dataset import DatasetSplit, OracleCase
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.validation import require
from careevidence.evaluation.contracts import (
    CandidateExecution,
    ExecutionStatus,
    Finding,
    MetricResult,
    ResultStatus,
    Task,
)
from careevidence.evaluation.identity import set_subject
from careevidence.evaluation.scorers.outcomes import CANDIDATE_FAILED, NoScore, Score, Scorer

_MACRO = Scorer("requirements.f1_macro", {})
_MICRO = Scorer("requirements.f1_micro", {})
_MISSING_RECALL = Scorer("requirements.missing_recall", {})
_NO_LABEL = NoScore(ResultStatus.NOT_APPLICABLE, "no_label")
_NO_MISSING_LABEL = NoScore(ResultStatus.NOT_APPLICABLE, "no_missing_label")
_MAX_ITEM_ID = 200


@dataclass(frozen=True, slots=True)
class RequirementLabels:
    """Expected status of each requirement of one case."""

    case_id: str
    split: DatasetSplit
    statuses: Mapping[str, RequirementStatus]

    @classmethod
    def from_oracle(cls, case: OracleCase) -> RequirementLabels:
        return cls(case.case_id, case.split, {e.requirement_id: e.status for e in case.expected})


@dataclass(slots=True)
class _Confusion:
    """Counts by status over the whole set."""

    labeled: Counter[RequirementStatus] = field(default_factory=Counter)
    claimed: Counter[RequirementStatus] = field(default_factory=Counter)
    right: Counter[RequirementStatus] = field(default_factory=Counter)
    wrong: list[Finding] = field(default_factory=list)
    missed_missing: list[Finding] = field(default_factory=list)

    def f1_counts(self, status: RequirementStatus) -> tuple[int, int]:
        """2 TP and 2 TP + FP + FN, which is the same as claimed plus labeled."""
        return 2 * self.right[status], self.claimed[status] + self.labeled[status]


def score_requirements(
    executions: Sequence[CandidateExecution], labels: Sequence[RequirementLabels]
) -> tuple[MetricResult, ...]:
    """Score one run of one candidate over a set of cases."""
    by_case = _match(executions, labels)
    subject = set_subject(list(by_case))
    if any(e.status is ExecutionStatus.FAILED for e in executions):
        outcomes: tuple[Score | NoScore, ...] = (CANDIDATE_FAILED,) * 3
    else:
        confusion = _count(executions, by_case)
        outcomes = (_macro(confusion), _micro(confusion), _missing_recall(confusion))
    return tuple(
        scorer.score_set(executions, subject, outcome)
        for scorer, outcome in zip((_MACRO, _MICRO, _MISSING_RECALL), outcomes, strict=True)
    )


def _match(
    executions: Sequence[CandidateExecution], labels: Sequence[RequirementLabels]
) -> dict[str, RequirementLabels]:
    """Refuse a set with a case missing, repeated or from another run."""
    by_case = {label.case_id: label for label in labels}
    require(len(by_case) == len(labels), "A case is labeled twice.")
    require(
        sorted(e.case_id for e in executions) == sorted(by_case),
        "Executions and labels must cover the same cases, once each.",
    )
    runs = {
        (e.origin, e.dataset_version, e.split, e.candidate, e.seed, e.repetition)
        for e in executions
    }
    require(len(runs) == 1, "A set must hold one run of one candidate over one split.")
    require(
        all(e.split is by_case[e.case_id].split for e in executions),
        "A label belongs to another split.",
    )
    require(
        all(e.task is Task.DRAFT for e in executions), "A retrieval execution has no requirements."
    )
    return by_case


def _count(
    executions: Sequence[CandidateExecution], by_case: Mapping[str, RequirementLabels]
) -> _Confusion:
    confusion = _Confusion()
    for execution in sorted(executions, key=lambda e: e.case_id):
        labels = by_case[execution.case_id].statuses
        claims = _claims(execution)
        for requirement_id in sorted(labels.keys() | claims.keys()):
            expected = labels.get(requirement_id)
            claimed = claims.get(requirement_id, set())
            confusion.claimed.update(claimed)
            if expected is not None:
                confusion.labeled[expected] += 1
                if claimed == {expected}:
                    confusion.right[expected] += 1
                    continue
            finding = Finding(
                reason_code=_reason(expected, claimed),
                item_id=f"{execution.case_id}/{requirement_id}"[:_MAX_ITEM_ID],
            )
            confusion.wrong.append(finding)
            if expected is RequirementStatus.MISSING:
                confusion.missed_missing.append(finding)
    return confusion


def _claims(execution: CandidateExecution) -> dict[str, set[RequirementStatus]]:
    """Group the distinct statuses claimed for each requirement."""
    claims: dict[str, set[RequirementStatus]] = {}
    for claim in execution.draft.requirements if execution.draft else ():
        claims.setdefault(claim.requirement_id, set()).add(claim.status)
    return claims


def _reason(expected: RequirementStatus | None, claimed: set[RequirementStatus]) -> str:
    if expected is None:
        return "unknown_requirement"
    if not claimed:
        return "omitted"
    return "conflicting_claims" if len(claimed) > 1 else "wrong_status"


def _macro(confusion: _Confusion) -> Score | NoScore:
    covered = [status for status in RequirementStatus if confusion.labeled[status]]
    if not covered:
        return _NO_LABEL
    ratios = [confusion.f1_counts(status) for status in covered]
    uncovered = [
        Finding(reason_code="status_without_label", item_id=status.value)
        for status in RequirementStatus
        if status not in covered
    ]
    return Score.ratio(sum(part / whole for part, whole in ratios), len(covered), uncovered)


def _micro(confusion: _Confusion) -> Score | NoScore:
    if not confusion.labeled:
        return _NO_LABEL
    ratios = [confusion.f1_counts(status) for status in RequirementStatus]
    return Score.ratio(
        sum(part for part, _ in ratios), sum(whole for _, whole in ratios), confusion.wrong
    )


def _missing_recall(confusion: _Confusion) -> Score | NoScore:
    labeled = confusion.labeled[RequirementStatus.MISSING]
    if not labeled:
        return _NO_MISSING_LABEL
    right = confusion.right[RequirementStatus.MISSING]
    return Score.ratio(right, labeled, confusion.missed_missing)
