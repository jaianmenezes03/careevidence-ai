"""How often a yes or no scorer agrees with people, by independent cluster (ADR-039).

The positive answer is always **the response has an error**, so recall says how many errors were
caught and a missed error is a false pass. A measure without a denominator is ``None``, never
zero. This module calls no judge and reads no label file.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from math import isfinite
from random import Random

from careevidence.domain.validation import require


@dataclass(frozen=True, slots=True)
class Judgment:
    """Two answers about one response: has it an error?

    ``reference`` is the final human label and ``verdict`` the answer of the scorer, or ``None``
    when it gave no valid one. For the agreement between two reviewers, each takes one side.
    A response to which the question does not apply has no judgment.
    """

    response_id: str
    cluster_id: str
    reference: bool
    verdict: bool | None


@dataclass(frozen=True, slots=True)
class Confusion:
    """Counts of the responses that have both answers."""

    caught: int = 0
    missed: int = 0
    false_alarms: int = 0
    cleared: int = 0

    def __post_init__(self) -> None:
        require(
            min(self.caught, self.missed, self.false_alarms, self.cleared) >= 0,
            "A count cannot be negative.",
        )

    def __add__(self, other: Confusion) -> Confusion:
        return Confusion(
            self.caught + other.caught,
            self.missed + other.missed,
            self.false_alarms + other.false_alarms,
            self.cleared + other.cleared,
        )

    @property
    def total(self) -> int:
        return self.caught + self.missed + self.false_alarms + self.cleared

    @property
    def agreement(self) -> float | None:
        return _ratio(self.caught + self.cleared, self.total)

    @property
    def precision(self) -> float | None:
        return _ratio(self.caught, self.caught + self.false_alarms)

    @property
    def recall(self) -> float | None:
        return _ratio(self.caught, self.caught + self.missed)

    @property
    def f1(self) -> float | None:
        return _ratio(2 * self.caught, 2 * self.caught + self.missed + self.false_alarms)

    @property
    def false_positive_rate(self) -> float | None:
        """Share of the good responses that the scorer refused."""
        return _ratio(self.false_alarms, self.false_alarms + self.cleared)

    @property
    def false_negative_rate(self) -> float | None:
        """Share of the errors that the scorer let pass."""
        return _ratio(self.missed, self.caught + self.missed)

    @property
    def kappa(self) -> float | None:
        """Cohen's kappa. It has no value when both sides gave one same answer to everything."""
        by_chance = (self.caught + self.missed) * (self.caught + self.false_alarms) + (
            self.false_alarms + self.cleared
        ) * (self.missed + self.cleared)
        return _ratio(
            self.total * (self.caught + self.cleared) - by_chance, self.total**2 - by_chance
        )


@dataclass(frozen=True, slots=True)
class Agreement:
    """The counts of one scorer, with the responses that it did not answer beside them."""

    confusion: Confusion
    unanswered_errors: int
    unanswered_good: int
    error_clusters: int
    clusters: int

    @property
    def errors(self) -> int:
        """Responses with an error in the reference, answered by the scorer or not."""
        return self.confusion.caught + self.confusion.missed + self.unanswered_errors

    @property
    def coverage(self) -> float | None:
        answered = self.confusion.total
        return _ratio(answered, answered + self.unanswered_errors + self.unanswered_good)


@dataclass(frozen=True, slots=True)
class ResamplePlan:
    """Choices of an interval, fixed before any score is seen."""

    seed: int
    resamples: int = 10_000
    alpha: float = 0.05

    def __post_init__(self) -> None:
        require(self.resamples >= 1_000, "The plan has too few resamples.")
        require(0 < self.alpha < 1, "Alpha must be between zero and one.")


@dataclass(frozen=True, slots=True)
class ClusterInterval:
    """A percentile interval. ``None`` at both ends means that the sample cannot give one.

    ``undefined`` counts the resamples in which the measure had no value. Each of them is taken
    as worse than every value at the low end and as better at the high end, so it can only make
    the interval wider.
    """

    low: float | None
    high: float | None
    undefined: int


@dataclass(frozen=True, slots=True)
class KappaDifference:
    """Kappa of the first scorer minus the second, on the responses that both answered."""

    difference: float | None
    interval: ClusterInterval
    left_out: int


def summarize(judgments: Iterable[Judgment]) -> Agreement:
    """Count the answers, and what is missing among them."""
    items = _unique(judgments)
    unanswered = [item for item in items if item.verdict is None]
    return Agreement(
        confusion=_count(items),
        unanswered_errors=sum(item.reference for item in unanswered),
        unanswered_good=sum(not item.reference for item in unanswered),
        error_clusters=len({item.cluster_id for item in items if item.reference}),
        clusters=len({item.cluster_id for item in items}),
    )


def confusion_interval(
    judgments: Iterable[Judgment],
    measure: Callable[[Confusion], float | None],
    plan: ResamplePlan,
) -> ClusterInterval:
    """Draw whole clusters with replacement and add their counts before each measure.

    A cluster in which the scorer answered nothing is drawn too, with no counts.
    """
    groups = [_count(items) for items in _by_cluster(_unique(judgments))]
    return _interval(groups, lambda drawn: measure(_add(drawn)), plan)


def kappa_difference(
    first: Iterable[Judgment], second: Iterable[Judgment], plan: ResamplePlan
) -> KappaDifference:
    """Compare two scorers on the same responses and labels, drawing the same clusters."""
    ours = {item.response_id: item for item in _unique(first)}
    theirs = {item.response_id: item for item in _unique(second)}
    require(
        {key: (item.cluster_id, item.reference) for key, item in ours.items()}
        == {key: (item.cluster_id, item.reference) for key, item in theirs.items()},
        "Both scorers need the same responses, clusters and labels.",
    )
    both = {
        key
        for key, item in ours.items()
        if item.verdict is not None and theirs[key].verdict is not None
    }
    # Clusters without a common answer stay, so both intervals of a report draw the same ones.
    groups = [
        (
            _count(item for item in items if item.response_id in both),
            _count(theirs[item.response_id] for item in items if item.response_id in both),
        )
        for items in _by_cluster(ours.values())
    ]
    return KappaDifference(
        difference=_kappa_gap(groups),
        interval=_interval(groups, _kappa_gap, plan),
        left_out=len(ours) - len(both),
    )


def repeat_stability(runs: Sequence[Mapping[str, bool | None]]) -> float:
    """Share of the responses with the same valid verdict in every run.

    A response without a valid verdict in some run is not stable. It is never left out.
    """
    require(len(runs) >= 2, "At least two runs are needed.")
    responses = runs[0].keys()
    require(bool(responses), "At least one response is needed.")
    require(all(run.keys() == responses for run in runs), "Every run needs the same responses.")
    stable = sum(
        runs[0][key] is not None and all(run[key] is runs[0][key] for run in runs)
        for key in responses
    )
    return stable / len(responses)


def best_cutoff(scores: Iterable[tuple[float | None, bool]]) -> float | None:
    """Cutoff with the highest kappa, for ``(score, has an error)`` of the fit part.

    A response passes when its score reaches the cutoff. Only the observed scores are tried, and
    a tie takes the highest one, which is the strictest. Missing scores choose nothing. The
    answer is ``None`` when no cutoff does better than chance.
    """
    known = [(score, error) for score, error in scores if score is not None]
    require(all(isfinite(score) for score, _ in known), "Scores must be finite.")
    best: tuple[float, float] | None = None
    for cutoff in {score for score, _ in known}:
        kappa = _tally((error, score < cutoff) for score, error in known).kappa
        if kappa is not None and kappa > 0:
            best = max(best or (kappa, cutoff), (kappa, cutoff))
    return best[1] if best else None


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _unique(judgments: Iterable[Judgment]) -> list[Judgment]:
    items = list(judgments)
    require(bool(items), "At least one judgment is needed.")
    require(len({item.response_id for item in items}) == len(items), "A response is repeated.")
    return items


def _by_cluster(items: Iterable[Judgment]) -> list[list[Judgment]]:
    """Group in a fixed order, so the same seed gives the same interval for any input order."""
    groups: dict[str, list[Judgment]] = defaultdict(list)
    for item in items:
        groups[item.cluster_id].append(item)
    return [groups[cluster] for cluster in sorted(groups)]


def _count(items: Iterable[Judgment]) -> Confusion:
    return _tally((item.reference, item.verdict) for item in items if item.verdict is not None)


def _tally(answers: Iterable[tuple[bool, bool]]) -> Confusion:
    found = list(answers)
    return Confusion(
        caught=found.count((True, True)),
        missed=found.count((True, False)),
        false_alarms=found.count((False, True)),
        cleared=found.count((False, False)),
    )


def _add(groups: Iterable[Confusion]) -> Confusion:
    return sum(groups, Confusion())


def _kappa_gap(groups: Sequence[tuple[Confusion, Confusion]]) -> float | None:
    ours = _add(first for first, _ in groups).kappa
    theirs = _add(second for _, second in groups).kappa
    return None if ours is None or theirs is None else ours - theirs


def _interval[G](
    groups: Sequence[G], measure: Callable[[Sequence[G]], float | None], plan: ResamplePlan
) -> ClusterInterval:
    rng = Random(plan.seed)  # noqa: S311
    drawn = [measure(rng.choices(groups, k=len(groups))) for _ in range(plan.resamples)]
    known = sorted(value for value in drawn if value is not None)
    undefined = plan.resamples - len(known)
    # The undefined resamples already fill the first places of each end.
    cut = int(plan.resamples * plan.alpha / 2) - undefined
    if cut < 0 or cut >= len(known):
        return ClusterInterval(None, None, undefined)
    return ClusterInterval(known[cut], known[-1 - cut], undefined)
