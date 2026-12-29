"""Build metric results, so every scorer fills the identity fields the same way."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from careevidence.evaluation.contracts import (
    CandidateExecution,
    CaseSubject,
    Finding,
    MetricResult,
    ResultStatus,
    SetSubject,
)
from careevidence.evaluation.identity import candidate_sha256, canonical_sha256, output_sha256

ENGINE = "careevidence"


@dataclass(frozen=True, slots=True)
class Score:
    """A value, with its counts when it is a ratio."""

    value: float
    numerator: float | None = None
    denominator: float | None = None
    findings: tuple[Finding, ...] = ()

    @classmethod
    def ratio(cls, numerator: float, denominator: float, findings: Sequence[Finding] = ()) -> Score:
        return cls(numerator / denominator, numerator, denominator, tuple(findings))


@dataclass(frozen=True, slots=True)
class NoScore:
    """The reason why there is no value."""

    status: ResultStatus
    reason_code: str


CANDIDATE_FAILED = NoScore(ResultStatus.ERROR, "candidate_failed")
# Nobody knows what such an output used or claimed, so it is never an empty draft.
OUTPUT_NOT_PARSED = NoScore(ResultStatus.ERROR, "output_not_parsed")


@dataclass(frozen=True, slots=True)
class Scorer:
    """Metric, scorer version and configuration, all part of the identity of a score."""

    metric_id: str
    config: Mapping[str, str | int]
    metric_version: int = 1
    scorer_version: str = "1"

    def score_case(self, execution: CandidateExecution, outcome: Score | NoScore) -> MetricResult:
        subject = CaseSubject(
            kind="case",
            case_id=execution.case_id,
            execution_id=execution.execution_id,
            query_id=execution.query_id,
        )
        return self._result(execution, subject, output_sha256(execution), outcome)

    def score_set(
        self,
        executions: Sequence[CandidateExecution],
        subject: SetSubject,
        outcome: Score | NoScore,
    ) -> MetricResult:
        """Score executions that share candidate, dataset, split, seed and repetition."""
        outputs = sorted([e.case_id, output_sha256(e)] for e in executions)
        return self._result(executions[0], subject, canonical_sha256(outputs), outcome)

    def _result(
        self,
        execution: CandidateExecution,
        subject: CaseSubject | SetSubject,
        outputs: str,
        outcome: Score | NoScore,
    ) -> MetricResult:
        scored = outcome if isinstance(outcome, Score) else None
        missing = outcome if isinstance(outcome, NoScore) else None
        return MetricResult(
            schema_version=1,
            origin=execution.origin,
            dataset_version=execution.dataset_version,
            split=execution.split,
            subject=subject,
            candidate_id=execution.candidate.candidate_id,
            candidate_sha256=candidate_sha256(execution.candidate),
            output_sha256=outputs,
            seed=execution.seed,
            repetition=execution.repetition,
            metric_id=self.metric_id,
            metric_version=self.metric_version,
            scorer_engine=ENGINE,
            scorer_version=self.scorer_version,
            scorer_config_sha256=canonical_sha256(dict(self.config)),
            status=missing.status if missing else ResultStatus.SUCCESS,
            reason_code=missing.reason_code if missing else None,
            value=scored.value if scored else None,
            numerator=scored.numerator if scored else None,
            denominator=scored.denominator if scored else None,
            findings=scored.findings if scored else (),
            trace_id=execution.trace_id if isinstance(subject, CaseSubject) else None,
        )
