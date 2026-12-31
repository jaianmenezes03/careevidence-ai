"""Agreement measures against values worked out by hand and full enumeration."""

from __future__ import annotations

from itertools import product

import pytest

from careevidence.domain.errors import ValidationError
from careevidence.evaluation.agreement import (
    Confusion,
    Judgment,
    ResamplePlan,
    best_cutoff,
    confusion_interval,
    kappa_difference,
    repeat_stability,
    summarize,
)

PLAN = ResamplePlan(seed=7, resamples=20_000)


def judge(cluster: str, *answers: tuple[bool, bool | None]) -> list[Judgment]:
    """One judgment for each ``(reference, verdict)``, all in one cluster."""
    return [
        Judgment(f"{cluster}_{number}", cluster, reference, verdict)
        for number, (reference, verdict) in enumerate(answers)
    ]


CAUGHT, MISSED, ALARM, CLEARED = (True, True), (True, False), (False, True), (False, False)


def test_measures_match_the_values_worked_out_by_hand() -> None:
    # 50 responses. Observed agreement is 35/50 = 0.7. By chance it is
    # (25 * 30 + 25 * 20) / 2500 = 0.5, so kappa is 0.2 / 0.5.
    counts = Confusion(caught=20, missed=5, false_alarms=10, cleared=15)
    assert counts.agreement == pytest.approx(0.7)
    assert counts.kappa == pytest.approx(0.4)
    assert counts.precision == pytest.approx(20 / 30)
    assert counts.recall == pytest.approx(0.8)
    assert counts.f1 == pytest.approx(40 / 55)
    assert counts.false_positive_rate == pytest.approx(10 / 25)
    assert counts.false_negative_rate == pytest.approx(5 / 25)


def test_kappa_is_symmetric_and_goes_from_minus_one_to_one() -> None:
    assert Confusion(20, 5, 10, 15).kappa == Confusion(20, 10, 5, 15).kappa
    assert Confusion(caught=3, cleared=3).kappa == 1
    assert Confusion(missed=3, false_alarms=3).kappa == -1
    # A scorer that passes everything agrees 90% of the time and is no better than chance.
    lazy = Confusion(missed=1, cleared=9)
    assert (lazy.agreement, lazy.kappa) == (0.9, 0)


def test_a_measure_without_a_denominator_has_no_value() -> None:
    empty = Confusion()
    assert {empty.agreement, empty.precision, empty.recall, empty.f1, empty.kappa} == {None}
    only_good = Confusion(cleared=4)
    assert only_good.agreement == 1
    assert (only_good.kappa, only_good.recall, only_good.false_negative_rate) == (None,) * 3
    assert Confusion(caught=4).false_positive_rate is None


def test_a_negative_count_is_refused() -> None:
    with pytest.raises(ValidationError, match="negative"):
        Confusion(missed=-1)


def test_missing_verdicts_lower_the_coverage_and_stay_visible() -> None:
    found = summarize(
        judge("a", CAUGHT, MISSED, (True, None))
        + judge("b", CLEARED, (False, None))
        + judge("c", (True, None), CLEARED, CLEARED)
    )
    assert found.confusion == Confusion(caught=1, missed=1, cleared=3)
    assert (found.unanswered_errors, found.unanswered_good) == (2, 1)
    assert found.coverage == pytest.approx(5 / 8)
    # Errors without a verdict still count as errors of the sample.
    assert (found.errors, found.error_clusters, found.clusters) == (4, 2, 3)


@pytest.mark.parametrize(
    ("judgments", "message"),
    [([], "At least one"), (judge("a", CAUGHT) * 2, "repeated")],
)
def test_an_empty_or_repeated_sample_is_refused(judgments: list[Judgment], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        summarize(judgments)
    with pytest.raises(ValidationError, match=message):
        confusion_interval(judgments, lambda c: c.recall, PLAN)
    with pytest.raises(ValidationError, match=message):
        kappa_difference(judgments, judgments, PLAN)


def test_the_interval_draws_clusters_and_not_responses() -> None:
    # Recall is 1 in one cluster and 0 in the other. Of the 4 equally likely draws, one has
    # only the first and one only the second, so 25% of the means are at each end.
    split = judge("a", *[CAUGHT] * 50) + judge("b", *[MISSED] * 50)
    found = confusion_interval(split, lambda c: c.recall, PLAN)
    assert (found.low, found.high, found.undefined) == (0, 1, 0)
    # As 100 separate clusters the same answers give a narrow interval.
    alone = [Judgment(j.response_id, j.response_id, j.reference, j.verdict) for j in split]
    narrow = confusion_interval(alone, lambda c: c.recall, ResamplePlan(seed=7, resamples=2_000))
    assert narrow.low is not None
    assert narrow.high is not None
    assert narrow.low > 0.35
    assert narrow.high < 0.65


def test_the_interval_matches_full_enumeration() -> None:
    counts = [Confusion(3, 1, 0, 4), Confusion(1, 2, 1, 2), Confusion(4, 0, 2, 1)]
    counts += [Confusion(2, 1, 1, 3), Confusion(0, 1, 1, 5)]
    judgments = [
        item
        for name, c in zip("abcde", counts, strict=True)
        for item in judge(
            name,
            *[CAUGHT] * c.caught,
            *[MISSED] * c.missed,
            *[ALARM] * c.false_alarms,
            *[CLEARED] * c.cleared,
        )
    ]
    exact = sorted(
        kappa
        for drawn in product(counts, repeat=5)
        if (kappa := sum(drawn, Confusion()).kappa) is not None
    )
    assert len(exact) == 5**5
    found = confusion_interval(judgments, lambda c: c.kappa, PLAN)
    assert found.low is not None
    assert found.high is not None
    below = sum(value <= found.low + 1e-9 for value in exact) / len(exact)
    above = sum(value >= found.high - 1e-9 for value in exact) / len(exact)
    assert below == pytest.approx(0.025, abs=0.01)
    assert above == pytest.approx(0.025, abs=0.01)


def test_the_seed_and_not_the_order_decides_the_interval() -> None:
    sample = [
        item
        for number in range(8)
        for item in judge(f"c{number}", *[CAUGHT] * (number + 1), *[MISSED] * (9 - number))
    ]

    def draws(items: list[Judgment], seed: int) -> list[Confusion]:
        seen: list[Confusion] = []

        def measure(counts: Confusion) -> float | None:
            seen.append(counts)
            return counts.recall

        confusion_interval(items, measure, ResamplePlan(seed=seed, resamples=1_000))
        return seen

    # Every draw is compared, because the ends of two different samples can be equal.
    assert draws(sample, 7) == draws(sample[::-1], 7)
    assert draws(sample, 7) != draws(sample, 8)


def test_undefined_resamples_widen_the_interval_or_leave_none() -> None:
    # One cluster in three has an error, so (2/3) ** 3 = 30% of the draws have no recall.
    rare = judge("a", CAUGHT) + judge("b", CLEARED) + judge("c", CLEARED)
    found = confusion_interval(rare, lambda c: c.recall, PLAN)
    assert (found.low, found.high) == (None, None)
    assert found.undefined / PLAN.resamples == pytest.approx(8 / 27, abs=0.0142)
    # With an error in 3 of 5 clusters, (2/5) ** 5 = 1% of the draws have none. That is inside
    # the 2.5% of each end, so there is an interval, cut that much closer to the extremes.
    some = judge("a", CAUGHT) + judge("b", MISSED) + judge("c", CAUGHT, CAUGHT, MISSED)
    some += judge("d", CLEARED) + judge("e", CLEARED)
    known = confusion_interval(some, lambda c: c.recall, PLAN)
    assert 0 < known.undefined < PLAN.resamples * 0.025
    assert (known.low, known.high) == (0, 1)


def test_undefined_resamples_take_the_first_places_of_each_end() -> None:
    values = iter([None] * 10 + [float(number) for number in range(990)])
    found = confusion_interval(
        judge("a", CAUGHT), lambda _: next(values), ResamplePlan(seed=1, resamples=1_000)
    )
    # 25 places are cut from each end, and 10 of them are already taken.
    assert (found.low, found.high, found.undefined) == (15, 974, 10)


def test_two_scorers_are_compared_on_the_same_clusters() -> None:
    clusters = [f"c{number}" for number in range(6)]
    good = [item for name in clusters for item in judge(name, CAUGHT, CLEARED)]
    bad = [item for name in clusters for item in judge(name, MISSED, CLEARED)]
    found = kappa_difference(good, bad, PLAN)
    # Kappa is 1 against 0 in every draw, so pairing leaves no spread.
    assert (found.difference, found.interval.low, found.interval.high) == (1, 1, 1)
    assert kappa_difference(bad, good, PLAN).difference == -1
    same = kappa_difference(good, good, PLAN)
    assert (same.difference, same.interval.low, same.interval.high) == (0, 0, 0)


def test_a_response_that_one_scorer_missed_leaves_both_sides() -> None:
    first = judge("a", CAUGHT, CLEARED, (True, None)) + judge("b", CAUGHT, CLEARED)
    second = judge("a", CAUGHT, CLEARED, MISSED) + judge("b", CAUGHT, (False, None))
    found = kappa_difference(first, second, PLAN)
    # On the three common responses both scorers are perfect.
    assert (found.difference, found.left_out) == (0, 2)


def test_scorers_with_other_labels_or_responses_cannot_be_compared() -> None:
    base = judge("a", CAUGHT, CLEARED)
    for other in (judge("a", CAUGHT), judge("b", CAUGHT, CLEARED), judge("a", ALARM, CLEARED)):
        with pytest.raises(ValidationError, match="same responses"):
            kappa_difference(base, other, PLAN)


def test_stability_counts_a_missing_verdict_as_unstable() -> None:
    runs = [
        {"r1": True, "r2": False, "r3": True, "r4": None},
        {"r1": True, "r2": False, "r3": False, "r4": None},
        {"r1": True, "r2": None, "r3": True, "r4": None},
    ]
    assert repeat_stability(runs) == 0.25


def test_stability_needs_two_runs_of_the_same_responses() -> None:
    with pytest.raises(ValidationError, match="two runs"):
        repeat_stability([{"r1": True}])
    with pytest.raises(ValidationError, match="At least one response"):
        repeat_stability([{}, {}])
    with pytest.raises(ValidationError, match="same responses"):
        repeat_stability([{"r1": True}, {"r2": True}])


def test_the_cutoff_has_the_highest_kappa() -> None:
    # At 0.6 the two errors fail and the two good ones pass.
    assert best_cutoff([(0.2, True), (0.4, True), (0.6, False), (0.9, False)]) == 0.6


def test_a_tie_takes_the_strictest_cutoff() -> None:
    # Cutoffs 0.4 and 0.8 both give one mistake in four and a kappa of 0.5.
    assert best_cutoff([(0.2, True), (0.4, False), (0.6, True), (0.8, False)]) == 0.8


def test_there_is_no_cutoff_when_none_beats_chance() -> None:
    assert best_cutoff([(0.2, False), (0.9, True)]) is None
    assert best_cutoff([(0.2, True), (0.9, True)]) is None
    assert best_cutoff([(None, True), (None, False)]) is None


def test_missing_scores_do_not_move_the_cutoff_and_infinite_ones_are_refused() -> None:
    assert best_cutoff([(0.2, True), (0.6, False), (None, True), (None, False)]) == 0.6
    with pytest.raises(ValidationError, match="finite"):
        best_cutoff([(float("nan"), True), (0.5, False)])


def test_a_plan_with_few_resamples_or_a_wrong_alpha_is_refused() -> None:
    with pytest.raises(ValidationError, match="resamples"):
        ResamplePlan(seed=1, resamples=999)
    with pytest.raises(ValidationError, match="Alpha"):
        ResamplePlan(seed=1, alpha=1)
