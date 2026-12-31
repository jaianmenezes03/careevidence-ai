"""A challenger replaces its baseline only with clean gates and a corrected win."""

from __future__ import annotations

from typing import Any

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.comparison import ComparisonPlan
from careevidence.evaluation.contracts import CaseSubject, MetricResult, Origin, ResultStatus
from careevidence.evaluation.gates import Decision, GateStatus, decide
from careevidence.evaluation.promotion import PlannedPair, PromotionReason, decide_promotion
from tests.evaluation.builders import SHA_A, SHA_B, result
from tests.evaluation.test_gates import PLAN, QUALITY_GATE, SCOPE_GATE, policy, scores

SHA_C = "c" * 64
CASES = [f"case_{number}" for number in range(1, 9)]
CLUSTERS = {case_id: case_id for case_id in CASES}
STEADY = [0.2, 0.2, 0.2, 0.2, 0.2, 0.2, 0.2, 0.2]
# One negative cluster: p = 4/256 = 0.0156, which passes alone and not in a family of four.
ONE_LOSS = [0.2, 0.2, 0.2, 0.2, 0.2, 0.2, 0.2, -0.05]


def comparison_plan(comparisons: int = 1) -> ComparisonPlan:
    return ComparisonPlan(minimum_clusters=8, comparisons=comparisons, seed=1, resamples=2_000)


def run(candidate: str, values: list[float], **change: Any) -> tuple[MetricResult, ...]:
    fields: dict[str, Any] = {
        "origin": Origin.MEASURED,
        "split": DatasetSplit.CONFIRMATION,
        "candidate_id": f"candidate_{candidate[:1]}",
        "candidate_sha256": candidate,
        "metric_id": "retrieval.ndcg_at_k",
        "numerator": None,
        "denominator": None,
    }
    return tuple(
        result(
            subject=CaseSubject(kind="case", case_id=case_id, execution_id=f"run_{case_id}"),
            value=value,
            **(fields | change),
        )
        for case_id, value in zip(CASES, values, strict=True)
    )


def pair(gains: list[float], challenger: str = SHA_A, **change: Any) -> PlannedPair:
    return PlannedPair(
        run(SHA_B, [0.5] * 8, **change), run(challenger, [0.5 + g for g in gains], **change)
    )


def gates(first: float = 1.0) -> Decision:
    return decide(policy(SCOPE_GATE), PLAN, scores("scope.validity", first, 1.0))


def test_a_corrected_win_with_clean_gates_is_promoted() -> None:
    promotion = decide_promotion(gates(), [pair(STEADY)], CLUSTERS, comparison_plan())
    assert (promotion.status, promotion.reasons) == (GateStatus.PASS, ())
    assert promotion.family[0].adjusted_p_value == 2 / 2**8


@pytest.mark.parametrize("gains", [[-0.2] * 8, [0.0] * 8, [0.2, -0.2] * 4])
def test_a_losing_or_equal_challenger_is_refused(gains: list[float]) -> None:
    promotion = decide_promotion(gates(), [pair(gains)], CLUSTERS, comparison_plan())
    assert (promotion.status, promotion.reasons) == (
        GateStatus.FAIL,
        (PromotionReason.NOT_BETTER,),
    )


def test_the_whole_family_corrects_the_p_value_and_the_interval_alone_is_not_enough() -> None:
    alone = decide_promotion(gates(), [pair(ONE_LOSS)], CLUSTERS, comparison_plan())
    assert alone.status is GateStatus.PASS

    others = [pair([0.0] * 8, SHA_C)] * 3
    family = decide_promotion(gates(), [pair(ONE_LOSS), *others], CLUSTERS, comparison_plan(4))
    tested = family.family[0]
    assert tested.comparison.outcome == alone.family[0].comparison.outcome
    assert tested.adjusted_p_value == pytest.approx(4 * 4 / 256)
    assert family.reasons == (PromotionReason.NOT_BETTER,)


def test_the_loss_of_another_challenger_does_not_refuse_this_one() -> None:
    family = [pair(STEADY), pair([-0.2] * 8, SHA_C)]
    promotion = decide_promotion(gates(), family, CLUSTERS, comparison_plan(2))
    assert promotion.status is GateStatus.PASS


def test_every_comparison_of_the_challenger_must_win() -> None:
    family = [pair(STEADY), pair([0.0] * 8, metric_id="retrieval.recall_at_k")]
    promotion = decide_promotion(gates(), family, CLUSTERS, comparison_plan(2))
    assert promotion.reasons == (PromotionReason.NOT_BETTER,)


def test_a_broken_hard_gate_refuses_a_winner() -> None:
    promotion = decide_promotion(gates(0.5), [pair(STEADY)], CLUSTERS, comparison_plan())
    assert (promotion.status, promotion.reasons) == (
        GateStatus.FAIL,
        (PromotionReason.HARD_GATE_FAILED,),
    )


def test_an_undecided_hard_gate_leaves_a_winner_undecided() -> None:
    undecided = decide(policy(SCOPE_GATE), PLAN, [])
    promotion = decide_promotion(undecided, [pair(STEADY)], CLUSTERS, comparison_plan())
    assert (promotion.status, promotion.reasons) == (
        GateStatus.INCONCLUSIVE,
        (PromotionReason.HARD_GATE_UNDECIDED,),
    )


def test_a_missing_score_gives_no_promotion() -> None:
    planned = pair(STEADY)
    lost = planned.challenger[0].model_copy(
        update={"status": ResultStatus.ERROR, "value": None, "reason_code": "timeout"}
    )
    broken = PlannedPair(planned.baseline, (lost, *planned.challenger[1:]))
    promotion = decide_promotion(gates(), [broken], CLUSTERS, comparison_plan())
    assert (promotion.status, promotion.reasons) == (
        GateStatus.INCONCLUSIVE,
        (PromotionReason.NO_ESTIMATE,),
    )


def test_the_family_must_be_the_planned_one_and_include_the_challenger() -> None:
    with pytest.raises(ValidationError, match="every planned comparison"):
        decide_promotion(gates(), [pair(STEADY)], CLUSTERS, comparison_plan(2))
    with pytest.raises(ValidationError, match="no comparison of this challenger"):
        decide_promotion(gates(), [pair(STEADY, SHA_C)], CLUSTERS, comparison_plan())


def simulated_gates() -> Decision:
    change = {"origin": Origin.SIMULATED}
    found = [r.model_copy(update=change) for r in scores("scope.validity", 1.0, 1.0)]
    return decide(policy(SCOPE_GATE), PLAN.model_copy(update=change), found)


def test_simulated_gates_and_measured_gains_are_never_joined() -> None:
    simulated = pair(STEADY, origin=Origin.SIMULATED)
    other = pair(STEADY, SHA_C, origin=Origin.SIMULATED)
    for decision, family in (
        (simulated_gates(), [pair(STEADY)]),
        (gates(), [simulated]),
        (gates(), [pair(STEADY), other]),
    ):
        with pytest.raises(ValidationError, match="origin"):
            decide_promotion(decision, family, CLUSTERS, comparison_plan(len(family)))


def test_a_simulated_win_promotes_nobody() -> None:
    family = [pair(STEADY, origin=Origin.SIMULATED)]
    promotion = decide_promotion(simulated_gates(), family, CLUSTERS, comparison_plan())
    assert (promotion.status, promotion.reasons) == (
        GateStatus.INCONCLUSIVE,
        (PromotionReason.SIMULATED_RESULTS,),
    )


def test_a_policy_without_a_hard_gate_promotes_nobody() -> None:
    quality = decide(policy(QUALITY_GATE), PLAN, scores("retrieval.recall_at_k", 1.0, 1.0))
    promotion = decide_promotion(quality, [pair(STEADY)], CLUSTERS, comparison_plan())
    assert (promotion.status, promotion.reasons) == (
        GateStatus.INCONCLUSIVE,
        (PromotionReason.HARD_GATE_UNDECIDED,),
    )


def test_a_challenger_is_confirmed_only_on_the_confirmation_split() -> None:
    selection = pair(STEADY, split=DatasetSplit.SELECTION)
    with pytest.raises(ValidationError, match="confirmation split"):
        decide_promotion(gates(), [selection], CLUSTERS, comparison_plan())
