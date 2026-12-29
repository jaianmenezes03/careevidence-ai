"""Paired statistics over clusters, with the standard library only (ADR-037).

Every function takes one value per independent cluster. ``comparison`` builds those values
from scored cases and decides whether there is enough data to use them.
"""

from __future__ import annotations

from collections.abc import Sequence
from math import ceil, fsum, isfinite, sqrt, sumprod
from random import Random
from statistics import NormalDist

from careevidence.domain.validation import require

# Up to this size every sign assignment is counted: 2 ** 19 sums, because of the symmetry.
EXACT_LIMIT = 20
# Sums that differ only by rounding are ties, and a tie counts against the candidate.
_ROUNDING = 1e-9


def bootstrap_means(values: Sequence[float], *, resamples: int, seed: int) -> tuple[float, ...]:
    """Sorted means of samples drawn from the clusters with replacement."""
    _require_values(values)
    require(resamples >= 1, "At least one resample is needed.")
    rng = Random(seed)  # noqa: S311
    size = len(values)
    return tuple(sorted(fsum(rng.choices(values, k=size)) / size for _ in range(resamples)))


def percentile_interval(ordered_means: Sequence[float], *, alpha: float) -> tuple[float, float]:
    """Cut the same number of means from each end, at most ``alpha / 2`` of them."""
    _require_rate(alpha)
    require(bool(ordered_means), "An interval needs at least one mean.")
    cut = int(len(ordered_means) * alpha / 2)
    return ordered_means[cut], ordered_means[-1 - cut]


def sign_flip_p_value(values: Sequence[float], *, resamples: int, seed: int) -> float:
    """Two-sided p-value for a mean of zero, when each cluster could have either sign.

    It is exact up to ``EXACT_LIMIT`` clusters. Above it, signs are drawn at random and the
    observed one is counted too, so the p-value is never zero and never too small on average.
    """
    _require_values(values)
    require(resamples >= 1, "At least one resample is needed.")
    limit = abs(fsum(values)) - _ROUNDING * fsum(abs(value) for value in values)
    if len(values) <= EXACT_LIMIT:
        totals = _signed_sums(values)
        return sum(abs(total) >= limit for total in totals) / len(totals)
    rng = Random(seed)  # noqa: S311
    size = len(values)
    extreme = sum(
        abs(sumprod(values, rng.choices((1, -1), k=size))) >= limit for _ in range(resamples)
    )
    return (extreme + 1) / (resamples + 1)


def holm_adjust(p_values: Sequence[float | None]) -> tuple[float | None, ...]:
    """Holm-Bonferroni adjusted p-values, in the order given.

    ``None`` is a planned comparison without a result. It stays in the family as the largest
    p-value, so the others do not become easier to pass, and it stays ``None``.
    """
    require(
        all(p is None or 0 <= p <= 1 for p in p_values), "A p-value must be between zero and one."
    )
    known = sorted((p, index) for index, p in enumerate(p_values) if p is not None)
    adjusted: list[float | None] = [None] * len(p_values)
    highest = 0.0
    for rank, (p, index) in enumerate(known):
        highest = max(highest, min(1.0, (len(p_values) - rank) * p))
        adjusted[index] = highest
    return tuple(adjusted)


def smallest_testable_sample(*, alpha: float, comparisons: int = 1) -> int:
    """Fewest clusters whose best sign-flip p-value can pass the first step of Holm."""
    level = _corrected(alpha, comparisons)
    clusters = 1
    while 2 / 2**clusters > level:
        clusters += 1
    return clusters


def required_clusters(
    *, effect: float, spread: float, power: float, alpha: float, comparisons: int = 1
) -> int:
    """Clusters needed to detect a mean difference, by the normal approximation.

    ``spread`` is the standard deviation of the difference between clusters. With several
    comparisons the first step of Holm is assumed, which is the hardest one.
    """
    require(isfinite(effect) and effect > 0, "The effect must be positive.")
    _require_spread(spread)
    needed = ceil((_critical_sum(power, alpha, comparisons) * spread / effect) ** 2)
    return max(needed, smallest_testable_sample(alpha=alpha, comparisons=comparisons))


def detectable_effect(
    *, clusters: int, spread: float, power: float, alpha: float, comparisons: int = 1
) -> float:
    """Smallest mean difference that this many clusters can detect."""
    require(
        clusters >= smallest_testable_sample(alpha=alpha, comparisons=comparisons),
        "With so few clusters no difference can be detected.",
    )
    _require_spread(spread)
    return _critical_sum(power, alpha, comparisons) * spread / sqrt(clusters)


def _signed_sums(values: Sequence[float]) -> list[float]:
    """Every signed sum with the first sign fixed; the other half only mirrors these."""
    totals = [values[0]]
    for value in values[1:]:
        totals = [total + value for total in totals] + [total - value for total in totals]
    return totals


def _critical_sum(power: float, alpha: float, comparisons: int) -> float:
    require(0.5 <= power < 1, "Power must be at least one half and below one.")
    normal = NormalDist()
    return normal.inv_cdf(1 - _corrected(alpha, comparisons) / 2) + normal.inv_cdf(power)


def _corrected(alpha: float, comparisons: int) -> float:
    _require_rate(alpha)
    require(comparisons >= 1, "At least one comparison is needed.")
    return alpha / comparisons


def _require_rate(alpha: float) -> None:
    require(0 < alpha < 1, "Alpha must be between zero and one.")


def _require_spread(spread: float) -> None:
    require(isfinite(spread) and spread > 0, "The spread must be positive.")


def _require_values(values: Sequence[float]) -> None:
    require(bool(values), "At least one cluster is needed.")
    require(all(isfinite(value) for value in values), "Cluster values must be finite.")
