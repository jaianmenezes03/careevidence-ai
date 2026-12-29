"""Abstention: two metrics that are always read together, so silence cannot look like skill."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from careevidence.domain.dataset import DatasetSplit, OracleCase
from careevidence.domain.validation import require
from careevidence.evaluation.contracts import (
    CandidateExecution,
    Draft,
    ExecutionStatus,
    Finding,
    MetricResult,
    ResultStatus,
    Task,
)
from careevidence.evaluation.results import ResultSet, case_mean
from careevidence.evaluation.scorers.outcomes import (
    CANDIDATE_FAILED,
    OUTPUT_NOT_PARSED,
    NoScore,
    Score,
    Scorer,
)

_MISSED = Scorer("abstention.missed", {})
_NEEDLESS = Scorer("abstention.needless", {})
_HAS_ANSWER = NoScore(ResultStatus.NOT_APPLICABLE, "case_has_answer")
_MUST_ABSTAIN = NoScore(ResultStatus.NOT_APPLICABLE, "abstention_required")


@dataclass(frozen=True, slots=True)
class AbstentionLabel:
    """Whether one case has an answer at all."""

    case_id: str
    split: DatasetSplit
    must_abstain: bool

    @classmethod
    def from_oracle(cls, case: OracleCase) -> AbstentionLabel:
        """Without an applicable policy revision there is nothing to answer."""
        return cls(case.case_id, case.split, case.policy_revision is None)


def score_abstention(
    execution: CandidateExecution, label: AbstentionLabel
) -> tuple[MetricResult, MetricResult]:
    """Give the missed and the needless abstention, of which only one applies to a case."""
    require(
        (execution.case_id, execution.split) == (label.case_id, label.split),
        "The label belongs to another case or split.",
    )
    require(execution.task is Task.DRAFT, "A retrieval execution cannot abstain.")
    missed, needless = _outcomes(execution, label)
    return _MISSED.score_case(execution, missed), _NEEDLESS.score_case(execution, needless)


def _outcomes(
    execution: CandidateExecution, label: AbstentionLabel
) -> tuple[Score | NoScore, Score | NoScore]:
    if execution.status is ExecutionStatus.FAILED:
        return CANDIDATE_FAILED, CANDIDATE_FAILED
    draft = execution.draft
    if draft is None:
        return OUTPUT_NOT_PARSED, OUTPUT_NOT_PARSED
    if label.must_abstain:
        return _score(_answered(draft), "missed_abstention", label), _MUST_ABSTAIN
    return _HAS_ANSWER, _score(draft.abstained, "needless_abstention", label)


def _answered(draft: Draft) -> bool:
    """A draft that says it abstains and still makes claims has answered."""
    return not draft.abstained or bool(draft.requirements)


def _score(wrong: bool, reason: str, label: AbstentionLabel) -> Score:
    findings = [Finding(reason_code=reason, item_id=label.case_id)] if wrong else []
    return Score.ratio(len(findings), 1, findings)


@dataclass(frozen=True, slots=True)
class AbstentionCounts:
    """The four outcomes. A correct answer only means that an answer was due and was given."""

    correct_abstention: int = 0
    missed_abstention: int = 0
    needless_abstention: int = 0
    correct_answer: int = 0
    unscored: int = 0


def count_outcomes(results: Iterable[MetricResult]) -> AbstentionCounts:
    """Count the outcomes of one candidate from both metrics of every case."""
    unique = tuple(ResultSet(results))
    missed = [r for r in unique if r.metric_id == _MISSED.metric_id]
    needless = [r for r in unique if r.metric_id == _NEEDLESS.metric_id]
    require(len(missed) + len(needless) == len(unique), "Only abstention results can be counted.")
    for metric in (missed, needless):
        case_mean(metric)  # refuses an empty list, several candidates or splits, and repeats
    require(
        {_execution(r) for r in missed} == {_execution(r) for r in needless},
        "Each execution needs both abstention metrics.",
    )
    missed_values = [r.value for r in missed if r.value is not None]
    needless_values = [r.value for r in needless if r.value is not None]
    return AbstentionCounts(
        correct_abstention=missed_values.count(0),
        missed_abstention=missed_values.count(1),
        needless_abstention=needless_values.count(1),
        correct_answer=needless_values.count(0),
        unscored=len(missed) - len(missed_values) - len(needless_values),
    )


def _execution(result: MetricResult) -> tuple[object, ...]:
    return (
        result.subject,
        result.candidate_sha256,
        result.output_sha256,
        result.dataset_version,
        result.split,
        result.seed,
        result.repetition,
    )
