"""Paired comparison of two candidates by cluster."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.dataset import DatasetSplit, OracleCase
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.cases import load_cases
from careevidence.evaluation.comparison import (
    Comparison,
    ComparisonPlan,
    Estimate,
    Inconclusive,
    compare,
    connected_groups,
)
from careevidence.evaluation.contracts import CaseSubject, MetricResult, Origin, ResultStatus
from careevidence.evaluation.identity import set_subject
from tests.evaluation.builders import SHA_B, result, unscored

DATASET = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "h1"
PLAN = ComparisonPlan(minimum_clusters=6, comparisons=1, seed=7, resamples=1_000)
BASELINE = {"candidate_id": "candidate_baseline", "candidate_sha256": SHA_B}
CLUSTERS = {f"case_{number}": f"cluster_{number}" for number in range(1, 9)}


def subject(number: int) -> CaseSubject:
    return CaseSubject(kind="case", case_id=f"case_{number}", execution_id=f"execution_{number}")


def scored(number: int, value: float, **change: Any) -> MetricResult:
    counts = {"value": value, "numerator": None, "denominator": None}
    return result(**({"subject": subject(number)} | counts | change))


def scores(values: Sequence[float], **change: Any) -> list[MetricResult]:
    return [scored(number, value, **change) for number, value in enumerate(values, start=1)]


def estimate(comparison: Comparison) -> Estimate:
    assert isinstance(comparison.outcome, Estimate)
    return comparison.outcome


def case(case_id: str, patient: str, group: str, style: str) -> OracleCase:
    return OracleCase(
        case_id=case_id,
        tenant_id="tenant_fixture",
        patient_id=patient,
        request_id="request_fixture",
        policy_id="policy_fixture",
        policy_revision=None,
        as_of=datetime(2026, 1, 1, tzinfo=UTC),
        template_family=style,
        source_group_id=group,
        split=DatasetSplit.TRAIN,
        expected=(),
    )


def test_a_constant_gain_has_a_hand_computed_estimate() -> None:
    found = compare(scores([0.25] * 6, **BASELINE), scores([0.75] * 6), CLUSTERS, PLAN)
    assert (found.metric_id, found.clusters, found.pairs) == ("citation.validity", 6, 6)
    assert found.outcome == Estimate(gain=0.5, low=0.5, high=0.5, p_value=2 / 64)


def test_a_lower_score_is_a_gain_when_lower_is_better() -> None:
    metric = {"metric_id": "abstention.missed"}
    before, after = scores([1.0] * 6, **BASELINE, **metric), scores([0.0] * 6, **metric)
    assert estimate(compare(before, after, CLUSTERS, PLAN)).gain == 1.0
    assert estimate(compare(after, before, CLUSTERS, PLAN)).gain == -1.0


def test_clusters_weigh_the_same_whatever_their_size() -> None:
    # Cases 6, 7 and 8 share a cluster and gain 0, 0.5 and 1, so it gains 0.5. The other
    # five gain 0. The mean over clusters is 0.5 / 6, and over cases it would be 1.5 / 8.
    clusters = CLUSTERS | {"case_7": "cluster_6", "case_8": "cluster_6"}
    before = scores([0.0] * 8, **BASELINE)
    after = scores([0.0] * 5 + [0.0, 0.5, 1.0])
    found = compare(before, after, clusters, PLAN)
    assert (found.clusters, found.pairs) == (6, 8)
    assert estimate(found).gain == pytest.approx(0.5 / 6)


def test_repetitions_are_averaged_inside_their_case() -> None:
    # Case 1 gains 1 in each of three runs and case 2, of the same cluster, gains 0 once.
    clusters = CLUSTERS | {"case_2": "cluster_1"}
    before = scores([0.0] * 7, **BASELINE)
    after = scores([1.0] + [0.0] * 6)
    for repetition in (2, 3):
        before.append(scored(1, 0.0, repetition=repetition, **BASELINE))
        after.append(scored(1, 1.0, repetition=repetition))
    assert estimate(compare(before, after, clusters, PLAN)).gain == pytest.approx(0.5 / 6)


def test_the_order_of_the_results_does_not_matter() -> None:
    before = scores([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8], **BASELINE)
    after = scores([0.9, 0.1, 0.8, 0.3, 0.9, 0.2, 0.6, 0.9])
    expected = compare(before, after, CLUSTERS, PLAN)
    assert estimate(expected).low < estimate(expected).gain < estimate(expected).high
    before.reverse()
    after = after[3:] + after[:3]
    assert compare(before, after, CLUSTERS, PLAN) == expected


def test_too_few_clusters_give_no_interval() -> None:
    before, after = scores([0.0] * 8, **BASELINE), scores([1.0] * 8)
    five = {f"case_{number}": f"cluster_{number % 5}" for number in range(1, 9)}
    found = compare(before, after, five, PLAN)
    assert (found.clusters, found.pairs) == (5, 8)
    assert found.outcome is Inconclusive.TOO_FEW_CLUSTERS
    stricter = ComparisonPlan(minimum_clusters=9, comparisons=1, seed=7)
    assert compare(before, after, CLUSTERS, stricter).outcome is Inconclusive.TOO_FEW_CLUSTERS


@pytest.mark.parametrize(
    "status", [ResultStatus.ERROR, ResultStatus.SKIPPED, ResultStatus.NOT_APPLICABLE]
)
@pytest.mark.parametrize("missing_side", ["baseline", "candidate"])
def test_a_score_missing_on_one_side_is_inconclusive(
    status: ResultStatus, missing_side: str
) -> None:
    before, after = scores([0.0] * 7, **BASELINE), scores([1.0] * 7)
    if missing_side == "baseline":
        before.append(unscored(status, subject=subject(8), **BASELINE))
        after.append(scored(8, 1.0))
    else:
        before.append(scored(8, 0.0, **BASELINE))
        after.append(unscored(status, subject=subject(8)))
    found = compare(before, after, CLUSTERS, PLAN)
    assert found.outcome is Inconclusive.MISSING_SCORES
    counts = found.baseline_counts if missing_side == "baseline" else found.candidate_counts
    assert counts[status] == 1


def test_errors_on_both_sides_are_still_missing_scores() -> None:
    before, after = scores([0.0] * 7, **BASELINE), scores([1.0] * 7)
    before.append(unscored(ResultStatus.ERROR, subject=subject(8), **BASELINE))
    after.append(unscored(ResultStatus.ERROR, subject=subject(8)))
    assert compare(before, after, CLUSTERS, PLAN).outcome is Inconclusive.MISSING_SCORES


def test_a_case_that_applies_to_neither_side_is_left_out_and_counted() -> None:
    before, after = scores([0.0] * 6, **BASELINE), scores([1.0] * 6)
    before.append(unscored(ResultStatus.NOT_APPLICABLE, subject=subject(7), **BASELINE))
    after.append(unscored(ResultStatus.NOT_APPLICABLE, subject=subject(7)))
    found = compare(before, after, CLUSTERS, PLAN)
    assert (found.clusters, found.pairs, estimate(found).gain) == (6, 6, 1.0)
    assert found.baseline_counts[ResultStatus.NOT_APPLICABLE] == 1


def test_unpaired_cases_are_refused() -> None:
    before, after = scores([0.0] * 7, **BASELINE), scores([1.0] * 7)
    for left, right in ((before[:-1], after), (before, after[:-1])):
        with pytest.raises(ValidationError, match="1 result"):
            compare(left, right, CLUSTERS, PLAN)
    with pytest.raises(ValidationError, match="no pair"):
        compare(before, scores([1.0] * 7, seed=8), CLUSTERS, PLAN)


@pytest.mark.parametrize(
    "change",
    [
        {"metric_id": "scope.validity"},
        {"scorer_config_sha256": SHA_B},
        {"dataset_version": "fixtures-2"},
        {"split": DatasetSplit.SELECTION},
        {"origin": Origin.MEASURED},
    ],
)
def test_different_measurements_are_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="cannot be compared"):
        compare(scores([0.0] * 6, **BASELINE), scores([1.0] * 6, **change), CLUSTERS, PLAN)


def test_a_candidate_is_not_compared_with_itself() -> None:
    same = scores([1.0] * 6)
    with pytest.raises(ValidationError, match="itself"):
        compare(same, same, CLUSTERS, PLAN)


def test_a_set_result_never_enters_as_a_case() -> None:
    change = {"metric_id": "requirements.f1_micro", "subject": set_subject(["case_1"])}
    with pytest.raises(ValidationError, match="single cases"):
        compare([scored(1, 0.0, **change, **BASELINE)], [scored(1, 1.0, **change)], CLUSTERS, PLAN)


def test_a_case_without_a_cluster_is_refused() -> None:
    before, after = scores([0.0] * 7, **BASELINE), scores([1.0] * 7)
    known = {f"case_{number}": f"cluster_{number}" for number in range(1, 7)}
    with pytest.raises(ValidationError, match="no cluster"):
        compare(before, after, known, PLAN)


@pytest.mark.parametrize(
    "change",
    [
        {"minimum_clusters": 5},
        {"minimum_clusters": 6, "comparisons": 3},
        {"resamples": 999},
        {"alpha": 0.0001, "minimum_clusters": 20, "resamples": 9_998},
    ],
)
def test_a_plan_that_cannot_give_an_answer_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ComparisonPlan(**({"minimum_clusters": 6, "comparisons": 1, "seed": 7} | change))


def test_cases_are_linked_by_patient_group_or_style_also_through_others() -> None:
    cases = [
        case("case_d", "patient_2", "group_3", "style_3"),
        case("case_a", "patient_1", "group_1", "style_1"),
        case("case_c", "patient_3", "group_2", "style_3"),
        case("case_b", "patient_2", "group_2", "style_2"),
        case("case_e", "patient_4", "group_4", "style_4"),
        case("case_f", "patient_1", "group_5", "style_5"),
    ]
    expected = {
        "case_a": "case_a",
        "case_b": "case_b",
        "case_c": "case_b",
        "case_d": "case_b",
        "case_e": "case_e",
        "case_f": "case_a",
    }
    assert connected_groups(cases) == expected
    assert connected_groups(reversed(cases)) == expected
    with pytest.raises(ValidationError, match="repeated"):
        connected_groups([cases[0], cases[0]])


def test_two_clusters_that_meet_later_become_one() -> None:
    cases = [
        case("case_a", "patient_1", "group_1", "style_1"),
        case("case_b", "patient_2", "group_2", "style_2"),
        case("case_c", "patient_2", "group_3", "style_1"),
        case("case_d", "patient_4", "group_2", "style_4"),
    ]
    assert set(connected_groups(cases).values()) == {"case_a"}


def test_a_link_to_a_member_brings_its_whole_cluster() -> None:
    cases = [
        case("case_a", "patient_1", "group_1", "style_1"),
        case("case_b", "patient_2", "group_2", "style_2"),
        case("case_c", "patient_2", "group_3", "style_3"),
        case("case_d", "patient_1", "group_4", "style_3"),
    ]
    assert set(connected_groups(cases).values()) == {"case_a"}


@pytest.mark.parametrize(
    ("split", "clusters"),
    [(DatasetSplit.TRAIN, 3), (DatasetSplit.SELECTION, 1), (DatasetSplit.CONFIRMATION, 1)],
)
def test_the_current_splits_can_only_be_inconclusive(split: DatasetSplit, clusters: int) -> None:
    groups = connected_groups(load_cases(DATASET, [split]))
    assert len(set(groups.values())) == clusters
    subjects = [
        CaseSubject(kind="case", case_id=case_id, execution_id=f"execution_{case_id}")
        for case_id in groups
    ]
    before = [scored(0, 0.0, subject=s, split=split, **BASELINE) for s in subjects]
    after = [scored(0, 1.0, subject=s, split=split) for s in subjects]
    found = compare(before, after, groups, PLAN)
    assert (found.clusters, found.outcome) == (clusters, Inconclusive.TOO_FEW_CLUSTERS)
