"""Decide whether a challenger may replace its baseline (ADR-012, ADR-038)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.validation import require
from careevidence.evaluation.comparison import (
    Comparison,
    ComparisonPlan,
    Estimate,
    Inconclusive,
    compare,
)
from careevidence.evaluation.contracts import MetricResult, Origin
from careevidence.evaluation.gate_policy import Severity
from careevidence.evaluation.gates import Decision, GateStatus
from careevidence.evaluation.results import case_scores
from careevidence.evaluation.statistics import holm_adjust


@dataclass(frozen=True, slots=True)
class PlannedPair:
    """One planned comparison: a single metric of the baseline and of a challenger."""

    baseline: tuple[MetricResult, ...]
    challenger: tuple[MetricResult, ...]


class PromotionReason(StrEnum):
    HARD_GATE_FAILED = "hard_gate_failed"
    NOT_BETTER = "not_better"
    HARD_GATE_UNDECIDED = "hard_gate_undecided"
    NO_ESTIMATE = "no_estimate"
    SIMULATED_RESULTS = "simulated_results"


@dataclass(frozen=True, slots=True)
class TestedComparison:
    """A comparison with its p-value corrected for the whole family."""

    candidate_sha256: str
    comparison: Comparison
    adjusted_p_value: float | None
    won: bool


@dataclass(frozen=True, slots=True)
class Promotion:
    status: GateStatus
    reasons: tuple[PromotionReason, ...]
    family: tuple[TestedComparison, ...]


def decide_promotion(
    decision: Decision,
    family: Sequence[PlannedPair],
    clusters: Mapping[str, str],
    plan: ComparisonPlan,
) -> Promotion:
    """Ask for clean hard gates and a win in every comparison of this challenger.

    The family holds every planned comparison, also those of other challengers, because all of
    them enter the Holm correction. A win needs the corrected p-value and the interval together.
    The gates and the family share one origin, and simulated results promote nobody.
    """
    require(len(family) == plan.comparisons, "The family must hold every planned comparison.")
    tested = _test(family, clusters, plan)
    origins = {r.origin for pair in family for r in (*pair.baseline, *pair.challenger)}
    require(
        origins == {decision.origin},
        "The gates and the comparisons must have the same origin.",
    )
    own = [item for item in tested if item.candidate_sha256 == decision.candidate_sha256]
    require(bool(own), "The family has no comparison of this challenger.")
    reasons = tuple(dict.fromkeys(_reasons(decision, own)))
    return Promotion(_status(reasons), reasons, tested)


def _test(
    family: Sequence[PlannedPair], clusters: Mapping[str, str], plan: ComparisonPlan
) -> tuple[TestedComparison, ...]:
    comparisons = [compare(pair.baseline, pair.challenger, clusters, plan) for pair in family]
    estimates = [c.outcome if isinstance(c.outcome, Estimate) else None for c in comparisons]
    adjusted = holm_adjust([e.p_value if e else None for e in estimates])
    return tuple(
        TestedComparison(
            candidate_sha256=_challenger_of(pair),
            comparison=comparison,
            adjusted_p_value=p_value,
            won=estimate is not None
            and p_value is not None
            and p_value <= plan.alpha
            and estimate.low > 0,
        )
        for pair, comparison, estimate, p_value in zip(
            family, comparisons, estimates, adjusted, strict=True
        )
    )


def _challenger_of(pair: PlannedPair) -> str:
    first = next(iter(case_scores(pair.challenger)))
    require(
        first.split is DatasetSplit.CONFIRMATION,
        "A challenger is confirmed only on the confirmation split.",
    )
    return first.candidate_sha256


def _reasons(decision: Decision, own: Iterable[TestedComparison]) -> Iterable[PromotionReason]:
    hard = {gate.status for gate in decision.gates if gate.severity is Severity.HARD}
    if GateStatus.FAIL in hard:
        yield PromotionReason.HARD_GATE_FAILED
    if GateStatus.INCONCLUSIVE in hard or not hard:
        yield PromotionReason.HARD_GATE_UNDECIDED
    if decision.origin is not Origin.MEASURED:
        yield PromotionReason.SIMULATED_RESULTS
    for item in own:
        if isinstance(item.comparison.outcome, Inconclusive):
            yield PromotionReason.NO_ESTIMATE
        elif not item.won:
            yield PromotionReason.NOT_BETTER


def _status(reasons: Sequence[PromotionReason]) -> GateStatus:
    if not reasons:
        return GateStatus.PASS
    refused = {PromotionReason.HARD_GATE_FAILED, PromotionReason.NOT_BETTER}
    return GateStatus.FAIL if refused & set(reasons) else GateStatus.INCONCLUSIVE
