"""Compare a candidate with a baseline on the same cases, by independent cluster (ADR-037)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from statistics import fmean

from careevidence.domain.dataset import OracleCase
from careevidence.domain.errors import ValidationError
from careevidence.domain.validation import require
from careevidence.evaluation.contracts import CaseSubject, MetricResult, ResultStatus
from careevidence.evaluation.metrics import CATALOG, Direction
from careevidence.evaluation.results import (
    CANDIDATE_FIELDS,
    MEASUREMENT_FIELDS,
    ResultSet,
    case_scores,
)
from careevidence.evaluation.statistics import (
    bootstrap_means,
    percentile_interval,
    sign_flip_p_value,
    smallest_testable_sample,
)

# Case, query of the case if there is one, seed and repetition.
type _RunKey = tuple[str, str | None, int, int]


@dataclass(frozen=True, slots=True)
class ComparisonPlan:
    """Choices fixed before any score is seen.

    ``comparisons`` is the size of the family that Holm will correct, and
    ``minimum_clusters`` comes from ``required_clusters`` with the approved effect.
    """

    minimum_clusters: int
    comparisons: int
    seed: int
    alpha: float = 0.05
    resamples: int = 10_000

    def __post_init__(self) -> None:
        floor = smallest_testable_sample(alpha=self.alpha, comparisons=self.comparisons)
        require(
            self.minimum_clusters >= floor,
            f"The plan needs a minimum of at least {floor} clusters.",
        )
        require(
            self.resamples >= 1_000 and self.comparisons / (self.resamples + 1) <= self.alpha,
            "The plan has too few resamples.",
        )


class Inconclusive(StrEnum):
    """Why a comparison has no estimate."""

    MISSING_SCORES = "missing_scores"
    TOO_FEW_CLUSTERS = "too_few_clusters"


@dataclass(frozen=True, slots=True)
class Estimate:
    """Mean gain over the clusters. A positive gain is always better, whatever the metric.

    The p-value is not corrected. Pass every one of the family to ``holm_adjust``.
    """

    gain: float
    low: float
    high: float
    p_value: float


@dataclass(frozen=True, slots=True)
class Comparison:
    """An estimate, or the reason why there is none, always with its counts."""

    metric_id: str
    clusters: int
    pairs: int
    baseline_counts: Mapping[ResultStatus, int]
    candidate_counts: Mapping[ResultStatus, int]
    outcome: Estimate | Inconclusive


def connected_groups(cases: Iterable[OracleCase]) -> dict[str, str]:
    """Give each case the ID of its cluster, which is the first case ID in it.

    Cases are linked by patient, source group or writing style, also through other cases.
    """
    parents: dict[str, str] = {}
    first_with: dict[tuple[str, str], str] = {}
    for case in cases:
        require(case.case_id not in parents, "A case is repeated.")
        parents[case.case_id] = case.case_id
        for link in (
            ("patient", case.patient_id),
            ("group", case.source_group_id),
            ("style", case.template_family),
        ):
            linked = _root(first_with.setdefault(link, case.case_id), parents)
            first, last = sorted((linked, _root(case.case_id, parents)))
            parents[last] = first
    return {case_id: _root(case_id, parents) for case_id in parents}


def compare(
    baseline: Iterable[MetricResult],
    candidate: Iterable[MetricResult],
    clusters: Mapping[str, str],
    plan: ComparisonPlan,
) -> Comparison:
    """Compare one metric of two candidates that ran on the same cases, or the same queries.

    ``clusters`` maps each case. A query belongs to the cluster of its case.

    A case that does not apply to either side is left out and counted. Any other missing score
    makes the comparison inconclusive, because dropping the case could favor one side.
    """
    before, after = case_scores(baseline), case_scores(candidate)
    metric = _require_comparable(before, after)
    pairs = _pair(before, after)
    applicable = {key: pair for key, pair in pairs.items() if not _applies_to_neither(pair)}
    sign = 1 if _direction(metric) is Direction.HIGHER else -1
    gains = {
        key: sign * (new.value - old.value)
        for key, (old, new) in applicable.items()
        if old.value is not None and new.value is not None
    }
    by_cluster = _cluster_means(gains, clusters)
    outcome: Estimate | Inconclusive
    if len(gains) < len(applicable):
        outcome = Inconclusive.MISSING_SCORES
    elif len(by_cluster) < plan.minimum_clusters:
        outcome = Inconclusive.TOO_FEW_CLUSTERS
    else:
        outcome = _estimate(by_cluster, plan)
    return Comparison(
        metric.metric_id,
        len(by_cluster),
        len(gains),
        before.status_counts(),
        after.status_counts(),
        outcome,
    )


def _root(case_id: str, parents: Mapping[str, str]) -> str:
    while parents[case_id] != case_id:
        case_id = parents[case_id]
    return case_id


def _require_comparable(before: ResultSet, after: ResultSet) -> MetricResult:
    old, new = next(iter(before)), next(iter(after))
    require(
        all(getattr(old, name) == getattr(new, name) for name in ("origin", *MEASUREMENT_FIELDS)),
        "Results of different metrics, scorers, datasets, splits or origins cannot be compared.",
    )
    require(
        any(getattr(old, name) != getattr(new, name) for name in CANDIDATE_FIELDS),
        "A candidate cannot be compared with itself.",
    )
    return old


def _direction(result: MetricResult) -> Direction:
    definition = CATALOG.get(result.metric_id, result.metric_version)
    if definition is None:
        raise ValidationError("The metric version is not in the catalog.")
    return definition.direction


def _pair(before: ResultSet, after: ResultSet) -> dict[_RunKey, tuple[MetricResult, MetricResult]]:
    old, new = _by_run(before), _by_run(after)
    unpaired = len(old.keys() ^ new.keys())
    require(not unpaired, f"{unpaired} result(s) have no pair on the other side.")
    return {key: (old[key], new[key]) for key in old}


def _by_run(results: ResultSet) -> dict[_RunKey, MetricResult]:
    return {
        (r.subject.case_id, r.subject.query_id, r.seed, r.repetition): r
        for r in results
        if isinstance(r.subject, CaseSubject)
    }


def _applies_to_neither(pair: tuple[MetricResult, MetricResult]) -> bool:
    return all(result.status is ResultStatus.NOT_APPLICABLE for result in pair)


def _cluster_means(gains: Mapping[_RunKey, float], clusters: Mapping[str, str]) -> list[float]:
    """Average runs into queries, those into cases and these into clusters.

    No size gives extra weight. Without queries, the runs go straight into their case.
    """
    unknown = {case_id for case_id, _, _, _ in gains} - clusters.keys()
    require(not unknown, f"{len(unknown)} case(s) have no cluster.")
    by_query: dict[tuple[str, str | None], list[float]] = defaultdict(list)
    for (case_id, query_id, _, _), gain in gains.items():
        by_query[case_id, query_id].append(gain)
    by_case: dict[str, list[float]] = defaultdict(list)
    for (case_id, _), values in by_query.items():
        by_case[case_id].append(fmean(values))
    by_cluster: dict[str, list[float]] = defaultdict(list)
    for case_id, values in by_case.items():
        by_cluster[clusters[case_id]].append(fmean(values))
    # The order is fixed, so the same seed gives the same interval for any order of input.
    return [fmean(by_cluster[cluster]) for cluster in sorted(by_cluster)]


def _estimate(values: list[float], plan: ComparisonPlan) -> Estimate:
    means = bootstrap_means(values, resamples=plan.resamples, seed=plan.seed)
    low, high = percentile_interval(means, alpha=plan.alpha)
    p_value = sign_flip_p_value(values, resamples=plan.resamples, seed=plan.seed)
    return Estimate(fmean(values), low, high, p_value)
