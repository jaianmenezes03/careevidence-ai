"""Paired statistics against full enumeration and values worked out by hand."""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Sequence
from itertools import product

import pytest

from careevidence.domain.errors import ValidationError
from careevidence.evaluation.statistics import (
    EXACT_LIMIT,
    bootstrap_means,
    detectable_effect,
    holm_adjust,
    percentile_interval,
    required_clusters,
    sign_flip_p_value,
    smallest_testable_sample,
)

RESAMPLES = 20_000


def every_mean(values: Sequence[float]) -> list[float]:
    """Mean of each of the n ** n equally likely samples."""
    return sorted(sum(sample) / len(values) for sample in product(values, repeat=len(values)))


# With 0 and 1 the means are 0, 0.5, 0.5 and 1. With 0, 1 and 4 there are 27 samples, and the
# ten possible sums have 1, 3, 3, 1, 3, 6, 3, 3, 3 and 1 of them.
@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ((0.0, 1.0), {0: 1, 1: 2, 2: 1}),
        ((0.0, 1.0, 4.0), {0: 1, 1: 3, 2: 3, 3: 1, 4: 3, 5: 6, 6: 3, 8: 3, 9: 3, 12: 1}),
    ],
)
def test_bootstrap_draws_each_sample_as_often_as_full_enumeration(
    values: tuple[float, ...], expected: dict[int, int]
) -> None:
    size = len(values)
    assert Counter(round(mean * size) for mean in every_mean(values)) == expected
    drawn = Counter(
        round(mean * size) for mean in bootstrap_means(values, resamples=RESAMPLES, seed=11)
    )
    assert drawn.keys() == expected.keys()
    for total, count in expected.items():
        # Four standard errors of a proportion are at most 0.0142 with 20,000 samples.
        assert drawn[total] / RESAMPLES == pytest.approx(count / size**size, abs=0.0142)


def test_interval_matches_the_enumerated_one() -> None:
    values = (-0.1, 0.0, 0.1, 0.2, 0.4, 0.7)
    exact = every_mean(values)
    low, high = percentile_interval(
        bootstrap_means(values, resamples=RESAMPLES, seed=3), alpha=0.05
    )
    assert bisect_right(exact, low + 1e-9) / len(exact) == pytest.approx(0.025, abs=0.01)
    assert bisect_right(exact, high - 1e-9) / len(exact) == pytest.approx(0.975, abs=0.01)


def test_interval_cuts_the_same_number_from_each_end() -> None:
    means = tuple(float(number) for number in range(100))
    assert percentile_interval(means, alpha=0.05) == (2.0, 97.0)
    assert percentile_interval(means, alpha=0.2) == (10.0, 89.0)
    assert percentile_interval((1.0, 2.0), alpha=0.05) == (1.0, 2.0)


def test_only_the_seed_changes_a_resample() -> None:
    values = [0.1, 0.5, 0.2, 0.9]
    first = bootstrap_means(values, resamples=200, seed=1)
    assert first == bootstrap_means(values, resamples=200, seed=1)
    assert first != bootstrap_means(values, resamples=200, seed=2)


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([0.3], 1.0),
        ([1.0] * 6, 2 / 64),
        ([-1.0] * 6, 2 / 64),
        ([0.0] * 8, 1.0),
        # Sums of 1, 2 and 3 with any signs: only +6 and -6 reach 6.
        ([1.0, 2.0, 3.0], 2 / 8),
        # 1 + 2 - 3 is 0, and every sum is at least as far from zero.
        ([1.0, 2.0, -3.0], 1.0),
        # The observed sum is 4. The sums are +-6, +-4, +-2 and 0 twice.
        ([-1.0, 2.0, 3.0], 4 / 8),
        # The same case as above, where the ties differ only by rounding.
        ([-0.1, 0.2, 0.3], 4 / 8),
        ([0.1, 0.2, -0.3], 1.0),
        # Only +8 and -8 reach 8. Without a tolerance, rounding hides even the observed sum.
        ([0.1, 0.6, 0.1], 2 / 8),
    ],
)
def test_sign_flip_matches_hand_counts(values: list[float], expected: float) -> None:
    assert sign_flip_p_value(values, resamples=1, seed=0) == expected


def test_sign_flip_is_drawn_above_the_exact_limit_and_never_zero() -> None:
    assert sign_flip_p_value([1.0] * EXACT_LIMIT, resamples=9, seed=0) == 2 / 2**EXACT_LIMIT
    assert sign_flip_p_value([1.0] * (EXACT_LIMIT + 1), resamples=999, seed=0) == 1 / 1000


def test_drawn_p_value_agrees_with_the_binomial_one() -> None:
    # 17 of 25 clusters gain 1 and 8 lose 1. Two-sided binomial: P(X >= 17) * 2 = 0.1078.
    values = [1.0] * 17 + [-1.0] * 8
    assert sign_flip_p_value(values, resamples=RESAMPLES, seed=5) == pytest.approx(
        0.1078, abs=0.009
    )


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        # 0.01 * 3, then 0.03 * 2, then 0.04 * 1, which may not go below 0.06.
        ((0.01, 0.04, 0.03), (0.03, 0.06, 0.06)),
        ((0.9, 0.95), (1.0, 1.0)),
        ((0.02,), (0.02,)),
        # The missing one still counts, so 0.01 is multiplied by 3 and 0.03 by 2.
        ((0.01, None, 0.03), (0.03, None, 0.06)),
        ((), ()),
    ],
)
def test_holm_matches_hand_values(
    given: tuple[float | None, ...], expected: tuple[float | None, ...]
) -> None:
    adjusted = holm_adjust(given)
    assert [p is None for p in adjusted] == [p is None for p in expected]
    assert [p for p in adjusted if p is not None] == pytest.approx(
        [p for p in expected if p is not None]
    )


@pytest.mark.parametrize(("comparisons", "clusters"), [(1, 6), (3, 7), (7, 9)])
def test_smallest_testable_sample(comparisons: int, clusters: int) -> None:
    assert smallest_testable_sample(alpha=0.05, comparisons=comparisons) == clusters
    best = sign_flip_p_value([1.0] * clusters, resamples=1, seed=0)
    assert best * comparisons <= 0.05 < 2 * best * comparisons


# (1.95996 + 0.84162) ** 2 is 7.8489, times the squared ratio of spread and effect.
@pytest.mark.parametrize(("spread", "clusters"), [(0.10, 32), (0.20, 126), (0.30, 283)])
def test_required_clusters_match_the_plan(spread: float, clusters: int) -> None:
    assert required_clusters(effect=0.05, spread=spread, power=0.8, alpha=0.05) == clusters


@pytest.mark.parametrize(("spread", "effect"), [(0.10, 0.0362), (0.20, 0.0723), (0.30, 0.1085)])
def test_detectable_effects_match_the_plan(spread: float, effect: float) -> None:
    found = detectable_effect(clusters=60, spread=spread, power=0.8, alpha=0.05)
    assert found == pytest.approx(effect, abs=0.0001)


def test_more_comparisons_need_more_clusters() -> None:
    # Alpha / 5 is 0.01: (2.57583 + 0.84162) ** 2 * 4 is 46.7.
    assert required_clusters(effect=0.05, spread=0.10, power=0.8, alpha=0.05, comparisons=5) == 47
    # A large effect still needs a sample that the test can reject with.
    assert required_clusters(effect=1.0, spread=0.10, power=0.8, alpha=0.05) == 6


@pytest.mark.parametrize(
    "call",
    [
        lambda: bootstrap_means([], resamples=10, seed=0),
        lambda: bootstrap_means([float("nan")], resamples=10, seed=0),
        lambda: bootstrap_means([1.0], resamples=0, seed=0),
        lambda: percentile_interval([], alpha=0.05),
        lambda: percentile_interval([1.0], alpha=1.0),
        lambda: sign_flip_p_value([], resamples=10, seed=0),
        lambda: sign_flip_p_value([float("inf")], resamples=10, seed=0),
        lambda: sign_flip_p_value([1.0], resamples=0, seed=0),
        lambda: holm_adjust([0.5, 1.5]),
        lambda: holm_adjust([float("nan")]),
        lambda: smallest_testable_sample(alpha=0.0),
        lambda: smallest_testable_sample(alpha=0.05, comparisons=0),
        lambda: required_clusters(effect=0.0, spread=0.1, power=0.8, alpha=0.05),
        lambda: required_clusters(effect=0.1, spread=0.0, power=0.8, alpha=0.05),
        lambda: required_clusters(effect=0.1, spread=0.1, power=1.0, alpha=0.05),
        lambda: required_clusters(effect=0.1, spread=0.1, power=0.4, alpha=0.05),
        lambda: detectable_effect(clusters=5, spread=0.1, power=0.8, alpha=0.05),
        lambda: detectable_effect(clusters=6, spread=float("nan"), power=0.8, alpha=0.05),
    ],
)
def test_invalid_input_is_refused(call: Callable[[], object]) -> None:
    with pytest.raises(ValidationError):
        call()
