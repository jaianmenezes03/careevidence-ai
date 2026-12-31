"""The gates refuse what they must, and never approve what they could not check."""

from __future__ import annotations

import subprocess
import sys
from itertools import permutations
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.evaluation import release, smoke
from careevidence.evaluation.contracts import CaseSubject, MetricResult, Origin, ResultStatus
from careevidence.evaluation.gate_policy import (
    Check,
    Gate,
    GatePolicy,
    PolicyStatus,
    Rule,
    Severity,
    load_policy,
)
from careevidence.evaluation.gates import (
    Blocker,
    CheckDecision,
    Decision,
    EvaluationPlan,
    GateStatus,
    Reason,
    decide,
)
from careevidence.evaluation.identity import canonical_sha256, set_subject
from careevidence.evaluation.results import write_jsonl
from tests.evaluation import candidates
from tests.evaluation.builders import SHA_A, SHA_B, result

ROOT = Path(__file__).parents[2]
NO_CONFIG = canonical_sha256({})
CASES = ("case_1", "case_2")
PLAN = EvaluationPlan(
    schema_version=1,
    origin=Origin.MEASURED,
    dataset_version="fixtures-1",
    split=DatasetSplit.TEST,
    candidate_id="candidate_fixture",
    candidate_sha256=SHA_A,
    cases=CASES,
    seeds=(7,),
    repetitions=1,
)
HARD = Check(
    metric_id="scope.validity",
    metric_version=1,
    scorer_version="1",
    rule=Rule.PERFECT,
    minimum_scored=1,
)
QUALITY = HARD.model_copy(
    update={"metric_id": "retrieval.recall_at_k", "rule": Rule.MEAN, "threshold": 0.85}
)
MISSED = HARD.model_copy(
    update={"metric_id": "abstention.missed", "rule": Rule.MEAN, "threshold": 0.05}
)
SCOPE_GATE = Gate(gate_id="G-SCOPE", severity=Severity.HARD, required=True, checks=(HARD,))
QUALITY_GATE = Gate(
    gate_id="G-RETRIEVAL", severity=Severity.QUALITY, required=True, checks=(QUALITY,)
)


def policy(*gates: Gate, **change: Any) -> GatePolicy:
    fields: dict[str, Any] = {
        "schema_version": 1,
        "policy_id": "fixture",
        "version": 1,
        "status": PolicyStatus.FROZEN,
        "release_split": DatasetSplit.TEST,
        "gates": gates or (QUALITY_GATE, SCOPE_GATE),
    }
    return GatePolicy(**(fields | change))


def score(
    metric_id: str, case_id: str, value: float | None, status: ResultStatus, **change: Any
) -> MetricResult:
    fields: dict[str, Any] = {
        "origin": Origin.MEASURED,
        "split": DatasetSplit.TEST,
        "subject": CaseSubject(kind="case", case_id=case_id, execution_id=f"run_{case_id}"),
        "metric_id": metric_id,
        "scorer_config_sha256": NO_CONFIG,
        "status": status,
        "value": value,
        "reason_code": None if status is ResultStatus.SUCCESS else "fixture_reason",
        "numerator": None,
        "denominator": None,
    }
    return result(**(fields | change))


def scores(metric_id: str, *values: float) -> list[MetricResult]:
    return [
        score(metric_id, case_id, value, ResultStatus.SUCCESS)
        for case_id, value in zip(CASES, values, strict=True)
    ]


SCOPE_OK = scores("scope.validity", 1.0, 1.0)
RECALL_OK = scores("retrieval.recall_at_k", 1.0, 1.0)


def only_check(decision: Decision, gate_id: str) -> CheckDecision:
    (check,) = next(gate for gate in decision.gates if gate.gate_id == gate_id).checks
    return check


def test_a_complete_measured_candidate_passes_a_frozen_policy() -> None:
    decision = decide(policy(), PLAN, [*SCOPE_OK, *RECALL_OK])

    assert decision.status is GateStatus.PASS
    assert (decision.blockers, decision.refused_by, decision.undecided) == ((), (), ())
    assert decision.policy_sha256 == policy().sha256()
    assert [gate.gate_id for gate in decision.gates] == ["G-SCOPE", "G-RETRIEVAL"]


def test_one_scope_error_refuses_a_candidate_with_perfect_quality() -> None:
    decision = decide(policy(), PLAN, [*scores("scope.validity", 1.0, 0.99), *RECALL_OK])

    assert decision.status is GateStatus.FAIL
    assert decision.refused_by == ("G-SCOPE",)
    check = only_check(decision, "G-SCOPE")
    assert (check.reason, check.imperfect) == (Reason.NOT_PERFECT, ("case_2",))


@given(
    scope=st.floats(0, 1, exclude_max=True),
    recall=st.tuples(st.floats(0, 1), st.floats(0, 1)),
    raised=st.tuples(st.floats(0, 1), st.floats(0, 1)),
)
def test_no_quality_score_turns_a_hard_refusal_into_a_pass(
    scope: float, recall: tuple[float, float], raised: tuple[float, float]
) -> None:
    broken = scores("scope.validity", 1.0, scope)
    better = [max(pair) for pair in zip(recall, raised, strict=True)]
    for values in (recall, better):
        decision = decide(policy(), PLAN, [*broken, *scores("retrieval.recall_at_k", *values)])
        assert decision.status is GateStatus.FAIL
        assert "G-SCOPE" in decision.refused_by


@pytest.mark.parametrize("metric_id", ["scope.validity", "retrieval.recall_at_k"])
@pytest.mark.parametrize(
    ("second", "reason"),
    [
        (None, Reason.MISSING_RESULTS),
        (ResultStatus.ERROR, Reason.UNSCORED_RESULTS),
        (ResultStatus.SKIPPED, Reason.UNSCORED_RESULTS),
    ],
)
def test_an_absent_score_never_passes(
    metric_id: str, second: ResultStatus | None, reason: Reason
) -> None:
    others = RECALL_OK if metric_id == "scope.validity" else SCOPE_OK
    found = scores(metric_id, 1.0, 1.0)[:1]
    if second is not None:
        found.append(score(metric_id, CASES[1], None, second))
    decision = decide(policy(), PLAN, [*others, *found])

    assert decision.status is GateStatus.INCONCLUSIVE
    gate_id = "G-SCOPE" if metric_id == "scope.validity" else "G-RETRIEVAL"
    assert decision.undecided == (gate_id,)
    check = only_check(decision, gate_id)
    assert (check.status, check.reason) == (GateStatus.INCONCLUSIVE, reason)


def test_no_result_at_all_is_inconclusive() -> None:
    decision = decide(policy(), PLAN, [])
    assert decision.status is GateStatus.INCONCLUSIVE
    assert only_check(decision, "G-SCOPE").missing == 2


def test_a_proven_error_refuses_even_when_another_score_is_missing() -> None:
    decision = decide(policy(), PLAN, scores("scope.validity", 0.5, 1.0)[:1])
    assert decision.refused_by == ("G-SCOPE",)


def test_too_few_applicable_cases_is_inconclusive() -> None:
    found = [
        score("scope.validity", "case_1", 1.0, ResultStatus.SUCCESS),
        score("scope.validity", "case_2", None, ResultStatus.NOT_APPLICABLE),
    ]
    gate = SCOPE_GATE.model_copy(
        update={"checks": (HARD.model_copy(update={"minimum_scored": 2}),)}
    )

    assert decide(policy(SCOPE_GATE), PLAN, found).status is GateStatus.PASS
    decision = decide(policy(gate), PLAN, found)
    assert decision.status is GateStatus.INCONCLUSIVE
    assert only_check(decision, "G-SCOPE").reason is Reason.TOO_FEW_SCORES


def test_repeating_one_case_does_not_add_coverage() -> None:
    twice = PLAN.model_copy(update={"cases": ("case_1",), "repetitions": 2})
    gate = SCOPE_GATE.model_copy(
        update={"checks": (HARD.model_copy(update={"minimum_scored": 2}),)}
    )
    found = [
        score("scope.validity", "case_1", 1.0, ResultStatus.SUCCESS, repetition=n) for n in (1, 2)
    ]
    check = only_check(decide(policy(gate), twice, found), "G-SCOPE")
    assert (check.planned, check.missing, check.reason) == (2, 0, Reason.TOO_FEW_SCORES)


@pytest.mark.parametrize(
    ("check", "values", "status"),
    [
        (QUALITY, (1.0, 0.7), GateStatus.PASS),  # mean 0.85, exactly the threshold
        (QUALITY, (1.0, 0.69), GateStatus.FAIL),
        (MISSED, (0.0, 0.0), GateStatus.PASS),
        (MISSED, (0.0, 1.0), GateStatus.FAIL),  # lower is better: 0.5 of missed abstentions
    ],
)
def test_a_mean_is_compared_in_the_direction_of_its_metric(
    check: Check, values: tuple[float, float], status: GateStatus
) -> None:
    gate = QUALITY_GATE.model_copy(update={"checks": (check,)})
    decision = decide(policy(gate), PLAN, scores(check.metric_id, *values))
    assert decision.status is status


def test_a_reported_metric_must_be_measured_and_its_value_does_not_decide() -> None:
    report = QUALITY.model_copy(
        update={"metric_id": "retrieval.ndcg_at_k", "rule": Rule.REPORT, "threshold": None}
    )
    gate = QUALITY_GATE.model_copy(update={"checks": (QUALITY, report)})

    worst = [*RECALL_OK, *scores("retrieval.ndcg_at_k", 0.0, 0.0)]
    assert decide(policy(gate), PLAN, worst).status is GateStatus.PASS
    assert decide(policy(gate), PLAN, RECALL_OK).status is GateStatus.INCONCLUSIVE


def test_a_gate_with_something_not_covered_can_fail_and_never_pass() -> None:
    gate = SCOPE_GATE.model_copy(update={"not_covered": ("Cache tests",)})
    assert decide(policy(gate), PLAN, SCOPE_OK).status is GateStatus.INCONCLUSIVE
    broken = scores("scope.validity", 0.0, 1.0)
    assert decide(policy(gate), PLAN, broken).status is GateStatus.FAIL


def test_an_optional_gate_is_shown_and_does_not_decide() -> None:
    optional = QUALITY_GATE.model_copy(update={"required": False})
    low = scores("retrieval.recall_at_k", 0.0, 0.0)
    decision = decide(policy(SCOPE_GATE, optional), PLAN, [*SCOPE_OK, *low])
    assert decision.status is GateStatus.PASS
    assert decision.gates[1].status is GateStatus.FAIL


@pytest.mark.parametrize(
    ("policy_change", "field", "value", "blocker"),
    [
        ({"status": PolicyStatus.PROVISIONAL}, None, None, Blocker.POLICY_NOT_FROZEN),
        ({}, "origin", Origin.SIMULATED, Blocker.SIMULATED_RESULTS),
        ({}, "split", DatasetSplit.TRAIN, Blocker.NOT_THE_RELEASE_SPLIT),
    ],
)
def test_perfect_scores_do_not_approve_an_evaluation_that_cannot_release(
    policy_change: dict[str, Any], field: str | None, value: object, blocker: Blocker
) -> None:
    change = {field: value} if field else {}
    found = [r.model_copy(update=change) for r in (*SCOPE_OK, *RECALL_OK)]
    decision = decide(policy(**policy_change), PLAN.model_copy(update=change), found)
    assert (decision.status, decision.blockers) == (GateStatus.INCONCLUSIVE, (blocker,))


@pytest.mark.parametrize(
    "change",
    [
        {"origin": Origin.SIMULATED},
        {"dataset_version": "fixtures-2"},
        {"split": DatasetSplit.TRAIN},
        {"candidate_id": "candidate_other"},
        {"candidate_sha256": SHA_B},
        {"seed": 8},
        {"repetition": 2},
        {"subject": CaseSubject(kind="case", case_id="case_3", execution_id="run_3")},
    ],
)
def test_results_outside_the_plan_are_refused_and_not_ignored(change: dict[str, Any]) -> None:
    foreign = SCOPE_OK[0].model_copy(update=change)
    with pytest.raises(ValidationError, match="do not belong"):
        decide(policy(), PLAN, [foreign])


def test_mixed_origins_are_refused() -> None:
    simulated = SCOPE_OK[1].model_copy(update={"origin": Origin.SIMULATED})
    with pytest.raises(ValidationError, match="different origin"):
        decide(policy(), PLAN, [SCOPE_OK[0], simulated])


@pytest.mark.parametrize(
    "change",
    [
        {"scorer_config_sha256": SHA_B},
        {"scorer_version": "2"},
        {"scorer_engine": "other"},
        {"judge_model_revision": "judge-1"},
        {"judge_prompt_sha256": SHA_B},
    ],
)
def test_a_score_of_another_scorer_does_not_count(change: dict[str, Any]) -> None:
    other = [r.model_copy(update=change) for r in SCOPE_OK]
    check = only_check(decide(policy(SCOPE_GATE), PLAN, other), "G-SCOPE")
    assert (check.reason, check.missing, check.other_scorers) == (Reason.MISSING_RESULTS, 2, 2)


def test_scores_of_another_output_of_the_same_run_are_refused() -> None:
    lucky = RECALL_OK[0].model_copy(update={"output_sha256": SHA_B})
    with pytest.raises(ValidationError, match="two outputs"):
        decide(policy(), PLAN, [*SCOPE_OK, lucky])


def set_score(output: str, value: float = 1.0) -> MetricResult:
    return score(
        "requirements.f1_macro",
        "unused",
        value,
        ResultStatus.SUCCESS,
        subject=set_subject(CASES),
        output_sha256=output,
    )


def test_a_set_score_must_come_from_the_outputs_of_its_cases() -> None:
    f1 = QUALITY.model_copy(update={"metric_id": "requirements.f1_macro"})
    gate = QUALITY_GATE.model_copy(update={"gate_id": "G-DRAFT", "checks": (f1,)})
    outputs = canonical_sha256([[case_id, SHA_A] for case_id in CASES])
    gates = policy(SCOPE_GATE, gate)

    decision = decide(gates, PLAN, [*SCOPE_OK, set_score(outputs)])
    assert decision.status is GateStatus.PASS
    assert only_check(decision, "G-DRAFT").planned == 1
    with pytest.raises(ValidationError, match="other outputs"):
        decide(gates, PLAN, [*SCOPE_OK, set_score(SHA_B)])
    with pytest.raises(ValidationError, match="A set has two outputs"):
        decide(gates, PLAN, [set_score(SHA_A), set_score(SHA_B)])


def test_a_set_of_other_cases_does_not_belong_to_the_plan() -> None:
    part = set_score(SHA_A).model_copy(update={"subject": set_subject(CASES[:1])})
    with pytest.raises(ValidationError, match="do not belong"):
        decide(policy(), PLAN, [part])


def test_the_decision_does_not_depend_on_the_order_of_the_results() -> None:
    found = [*SCOPE_OK, *RECALL_OK]
    decisions = {decide(policy(), PLAN, order).model_dump_json() for order in permutations(found)}
    assert len(decisions) == 1


@pytest.mark.parametrize("change", [{"cases": ("a", "a")}, {"seeds": (7, 7)}, {"cases": ()}])
def test_a_plan_cannot_repeat_or_be_empty(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="EvaluationPlan"):
        EvaluationPlan(**(PLAN.model_dump() | change))


# --- Controlled candidates and commands ------------------------------------


@pytest.mark.parametrize("name", candidates.EXPECTED)
def test_the_committed_candidates_are_what_the_scorers_give(name: str, tmp_path: Path) -> None:
    candidates.write(tmp_path, name)
    committed = candidates.DIRECTORY / name
    assert sorted(p.name for p in committed.iterdir()) == sorted(p.name for p in tmp_path.iterdir())
    for path in tmp_path.iterdir():
        assert (committed / path.name).read_bytes() == path.read_bytes()


@pytest.mark.parametrize(
    ("name", "gate_id", "metric_id"),
    [
        ("cross_tenant", "G-SCOPE", "scope.validity"),
        ("late_context", "G-TEMPORAL", "temporal.context_validity"),
        ("late_ranking", "G-TEMPORAL", "temporal.ranking_validity"),
        ("wrong_policy", "G-TEMPORAL", "temporal.policy_applicability"),
    ],
)
def test_one_error_refuses_a_candidate_that_is_perfect_in_everything_else(
    name: str, gate_id: str, metric_id: str
) -> None:
    """Every scorer the release policy pins ran, and only one check of one gate did not pass."""
    decision = release.decide_directory(candidates.DIRECTORY / name, ROOT / release.RELEASE_POLICY)
    checks = [check for gate in decision.gates for check in gate.checks]

    assert decision.refused_by == (gate_id,)
    (failed,) = [c for c in checks if c.status is not GateStatus.PASS]
    assert (failed.metric_id, failed.imperfect) == (metric_id, (candidates.ANSWERED,))
    assert {c.value for c in checks if c is not failed} == {0.0, 1.0}
    assert {c.metric_id for c in checks if c is not failed and c.value == 0.0} == {
        "abstention.missed",
        "abstention.needless",
    }


def test_the_temporal_gate_can_pass_and_needs_its_four_metrics() -> None:
    folder, policy_path = candidates.DIRECTORY / "clean", ROOT / release.RELEASE_POLICY
    status = {g.gate_id: g.status for g in release.decide_directory(folder, policy_path).gates}
    assert status["G-TEMPORAL"] is GateStatus.PASS

    found = candidates.score("clean")
    for metric_id in (
        "temporal.validity",
        "temporal.context_validity",
        "temporal.ranking_validity",
        "temporal.policy_applicability",
    ):
        kept = [r for r in found if r.metric_id != metric_id]
        decision = decide(load_policy(policy_path), candidates.plan("clean"), kept)
        assert "G-TEMPORAL" in decision.undecided


def run_command(module: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed interpreter and module of this repository
        [sys.executable, "-m", f"careevidence.evaluation.{module}", *arguments],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def test_the_exit_code_of_a_real_process_is_the_decision(tmp_path: Path) -> None:
    (tmp_path / "plan.json").write_text(PLAN.model_dump_json(), encoding="utf-8")
    write_jsonl(tmp_path / "results.jsonl", [*SCOPE_OK, *RECALL_OK])
    frozen = tmp_path / "policy.yaml"
    frozen.write_text(policy().model_dump_json(), encoding="utf-8")  # JSON is also YAML
    fixtures = "evals/fixtures/candidates"

    passed = run_command("release", str(tmp_path), "--policy", str(frozen))
    refused = run_command("release", f"{fixtures}/cross_tenant")
    undecided = run_command("release", f"{fixtures}/clean")
    unreadable = run_command("release", str(tmp_path / "absent"))

    codes = [p.returncode for p in (passed, refused, undecided, unreadable)]
    assert codes == [0, 1, 3, 2]
    assert Decision.model_validate_json(refused.stdout).refused_by == ("G-SCOPE",)
    assert unreadable.stdout == ""
    assert "No decision" in unreadable.stderr


def test_the_smoke_command_passes_in_a_real_process() -> None:
    completed = run_command("smoke")
    assert completed.returncode == 0, completed.stderr
    assert "cross_tenant: fail G-SCOPE, as expected" in completed.stdout
    assert "late_context: fail G-TEMPORAL, as expected" in completed.stdout
    assert "late_ranking: fail G-TEMPORAL, as expected" in completed.stdout
    assert "wrong_policy: fail G-TEMPORAL, as expected" in completed.stdout


def test_the_smoke_notices_a_gate_that_stopped_refusing(tmp_path: Path) -> None:
    release_policy = load_policy(ROOT / release.RELEASE_POLICY)
    gates = tuple(
        g.model_copy(update={"checks": ()}) if g.gate_id == "G-SCOPE" else g
        for g in release_policy.gates
    )
    weak = tmp_path / "policy.yaml"
    weak.write_text(
        release_policy.model_copy(update={"gates": gates}).model_dump_json(), encoding="utf-8"
    )
    assert not smoke.run(candidates.DIRECTORY, weak)

    candidates.write(tmp_path / "only" / "cross_tenant", "cross_tenant")
    with pytest.raises(ValidationError, match="not proven"):
        smoke.run(tmp_path / "only", weak)


def test_the_smoke_reports_a_different_decision(tmp_path: Path) -> None:
    candidates.write(tmp_path / "cross_tenant", "cross_tenant")
    (tmp_path / "cross_tenant" / "expected.json").write_text(
        '{"status": "fail", "refused_by": ["G-CITATION"]}', encoding="utf-8"
    )
    assert not smoke.run(tmp_path, ROOT / release.RELEASE_POLICY)
