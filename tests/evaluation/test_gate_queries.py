"""The gates read results by query, and a query can neither go missing nor add weight."""

from __future__ import annotations

from typing import Any

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.cases import SplitMembers
from careevidence.evaluation.contracts import CaseSubject, MetricResult, Origin, ResultStatus
from careevidence.evaluation.gate_policy import (
    Check,
    Gate,
    GatePolicy,
    PolicyStatus,
    Rule,
    Severity,
)
from careevidence.evaluation.gates import (
    CheckDecision,
    Decision,
    EvaluationPlan,
    GateStatus,
    Reason,
    decide,
)
from careevidence.evaluation.identity import canonical_sha256, set_subject
from tests.evaluation.builders import SHA_A, SHA_B, result

OUTPUT_OF_CASE = "c" * 64
RECALL = "retrieval.recall_at_k"
QUERIES = {"case_1": ("q_1", "q_2", "q_3"), "case_2": ("q_4",), "case_3": ()}
FIELDS: dict[str, Any] = {
    "schema_version": 1,
    "origin": Origin.MEASURED,
    "dataset_version": "fixtures-1",
    "split": DatasetSplit.TEST,
    "candidate_id": "candidate_fixture",
    "candidate_sha256": SHA_A,
    "cases": tuple(QUERIES),
    "seeds": (7,),
    "repetitions": 1,
}
PLAN = EvaluationPlan(**FIELDS, queries=QUERIES)


def check(metric_id: str, rule: Rule, **change: Any) -> Check:
    fields: dict[str, Any] = {"metric_version": 1, "scorer_version": "1", "minimum_scored": 1}
    return Check(metric_id=metric_id, rule=rule, **(fields | change))


def policy(recall: Check) -> GatePolicy:
    scope = check("scope.validity", Rule.PERFECT)
    return GatePolicy(
        schema_version=1,
        policy_id="fixture",
        version=1,
        status=PolicyStatus.FROZEN,
        release_split=DatasetSplit.TEST,
        gates=(
            Gate(gate_id="G-SCOPE", severity=Severity.HARD, required=True, checks=(scope,)),
            Gate(gate_id="G-RETRIEVAL", severity=Severity.QUALITY, required=True, checks=(recall,)),
        ),
    )


POLICY = policy(check(RECALL, Rule.MEAN, threshold=0.6))


def scored(
    metric_id: str, case_id: str, query_id: str | None, value: float | None, **change: Any
) -> MetricResult:
    missing = value is None
    fields: dict[str, Any] = {
        "origin": Origin.MEASURED,
        "split": DatasetSplit.TEST,
        "subject": CaseSubject(
            kind="case", case_id=case_id, execution_id="execution_1", query_id=query_id
        ),
        "metric_id": metric_id,
        "output_sha256": OUTPUT_OF_CASE if query_id is None else canonical_sha256(query_id),
        "scorer_config_sha256": canonical_sha256({}),
        "status": ResultStatus.NOT_APPLICABLE if missing else ResultStatus.SUCCESS,
        "reason_code": "no_relevant_evidence" if missing else None,
        "value": value,
        "numerator": None,
        "denominator": None,
    }
    return result(**(fields | change))


def recall(**values: float | None) -> list[MetricResult]:
    owner = {query: case_id for case_id, queries in QUERIES.items() for query in queries}
    return [scored(RECALL, owner[query], query, value) for query, value in values.items()]


SCOPE_OK = [scored("scope.validity", case_id, None, 1.0) for case_id in QUERIES]
# A plan with queries needs the scope of each one too.
SCOPE_ALL = [
    *SCOPE_OK,
    *(scored("scope.validity", c, query, 1.0) for c, found in QUERIES.items() for query in found),
]
RECALL_OK = recall(q_1=1.0, q_2=1.0, q_3=1.0, q_4=1.0)


def retrieval(decision: Decision) -> CheckDecision:
    return next(g for g in decision.gates if g.gate_id == "G-RETRIEVAL").checks[0]


def test_queries_and_whole_cases_are_judged_in_one_decision() -> None:
    decision = decide(POLICY, PLAN, [*SCOPE_ALL, *RECALL_OK])
    assert decision.status is GateStatus.PASS
    assert (retrieval(decision).planned, retrieval(decision).missing) == (4, 0)


@pytest.mark.parametrize("absent", range(4))
def test_one_missing_query_leaves_the_gate_inconclusive(absent: int) -> None:
    kept = [found for index, found in enumerate(RECALL_OK) if index != absent]
    decision = decide(POLICY, PLAN, [*SCOPE_ALL, *kept])
    assert (decision.status, decision.undecided) == (GateStatus.INCONCLUSIVE, ("G-RETRIEVAL",))
    assert retrieval(decision).reason is Reason.MISSING_RESULTS
    assert retrieval(decision).missing == 1


@pytest.mark.parametrize(
    "foreign",
    [
        scored(RECALL, "case_1", "q_9", 1.0),
        scored(RECALL, "case_2", "q_1", 1.0),  # a planned query under another case
        scored(RECALL, "case_1", None, 1.0),  # a whole case where queries are planned
        scored(RECALL, "case_3", None, 1.0),  # a whole case that has no query
        scored("citation.validity", "case_1", "q_1", 1.0),  # a draft metric for one query
    ],
)
def test_a_result_that_answers_something_else_is_refused(foreign: MetricResult) -> None:
    with pytest.raises(ValidationError, match="do not belong"):
        decide(POLICY, PLAN, [*SCOPE_ALL, *RECALL_OK, foreign])


def test_a_case_with_many_queries_weighs_the_same_as_another() -> None:
    # Case 1 has 1, 1 and 1, and case 2 has 0. By case it is (1 + 0) / 2, and by query 3 / 4,
    # which would pass the threshold of 0.6.
    decision = decide(POLICY, PLAN, [*SCOPE_ALL, *recall(q_1=1.0, q_2=1.0, q_3=1.0, q_4=0.0)])
    assert retrieval(decision).value == 0.5
    assert retrieval(decision).reason is Reason.TARGET_MISSED


def test_repetitions_are_averaged_inside_their_query() -> None:
    # q_1 applies in both repetitions and gives 1 and 1. q_2 gives 0 once and does not apply in
    # the other. Case 1 has (1 + 0) / 2 and not 2 / 3, and case 2 has 1: 0.75 in all.
    plan = EvaluationPlan(
        **(FIELDS | {"cases": ("case_1", "case_2"), "repetitions": 2}),
        queries={"case_1": ("q_1", "q_2"), "case_2": ("q_4",)},
    )
    first = recall(q_1=1.0, q_2=0.0, q_4=1.0)
    second = [r.model_copy(update={"repetition": 2}) for r in recall(q_1=1.0, q_2=None, q_4=1.0)]
    assert retrieval(decide(POLICY, plan, [*first, *second])).value == 0.75


def test_a_query_without_an_answer_is_counted_and_is_not_a_zero() -> None:
    found = retrieval(decide(POLICY, PLAN, recall(q_1=1.0, q_2=None, q_3=None, q_4=1.0)))
    assert (found.value, found.status) == (1.0, GateStatus.PASS)
    assert found.status_counts[ResultStatus.NOT_APPLICABLE] == 2


def test_many_queries_of_one_case_do_not_add_coverage() -> None:
    two_cases = policy(check(RECALL, Rule.MEAN, threshold=0.6, minimum_scored=2))
    found = recall(q_1=1.0, q_2=1.0, q_3=1.0, q_4=None)
    assert retrieval(decide(two_cases, PLAN, found)).reason is Reason.TOO_FEW_SCORES
    assert retrieval(decide(two_cases, PLAN, RECALL_OK)).reason is None


def test_an_imperfect_query_is_named() -> None:
    perfect = policy(check(RECALL, Rule.PERFECT))
    found = retrieval(decide(perfect, PLAN, recall(q_1=1.0, q_2=0.5, q_3=1.0, q_4=1.0)))
    assert (found.reason, found.imperfect) == (Reason.NOT_PERFECT, ("q_2",))


def test_one_query_with_two_outputs_is_refused() -> None:
    lucky = scored("retrieval.ndcg_at_k", "case_1", "q_1", 1.0, output_sha256=SHA_B)
    with pytest.raises(ValidationError, match="two outputs"):
        decide(POLICY, PLAN, [*RECALL_OK, lucky])


def test_a_set_score_is_still_tied_to_the_outputs_of_whole_cases() -> None:
    def set_score(output: str) -> MetricResult:
        subject = set_subject(tuple(QUERIES))
        change = {"subject": subject, "output_sha256": output}
        return scored("requirements.f1_macro", "unused", None, 1.0, **change)

    outputs = canonical_sha256([[case_id, OUTPUT_OF_CASE] for case_id in QUERIES])
    found = [*SCOPE_ALL, *RECALL_OK]
    assert decide(POLICY, PLAN, [*found, set_score(outputs)]).status is GateStatus.PASS
    with pytest.raises(ValidationError, match="other outputs"):
        decide(POLICY, PLAN, [*found, set_score(SHA_B)])


@pytest.mark.parametrize(
    "queries",
    [
        {"case_1": ("q_1",), "case_2": ("q_4",)},  # case_3 is forgotten
        QUERIES | {"case_4": ("q_5",)},
        QUERIES | {"case_2": ("q_1",)},
        QUERIES | {"case_2": ("q_4", "q_4")},
        dict.fromkeys(QUERIES, ()),
    ],
)
def test_a_plan_with_unclear_queries_is_refused(queries: dict[str, tuple[str, ...]]) -> None:
    with pytest.raises(ValueError, match="EvaluationPlan"):
        EvaluationPlan(**FIELDS, queries=queries)


def test_a_plan_without_queries_is_written_and_hashed_as_before() -> None:
    old = {name: value for name, value in PLAN.model_dump(mode="json").items() if name in FIELDS}
    plan = EvaluationPlan(**FIELDS)
    assert plan.model_dump(mode="json") == old
    assert EvaluationPlan.model_validate_json(plan.model_dump_json()) == plan
    whole = [scored(RECALL, case_id, None, 1.0) for case_id in QUERIES]
    assert decide(POLICY, plan, [*SCOPE_OK, *whole]).plan_sha256 == canonical_sha256(old)


def test_queries_are_part_of_the_hash_of_a_plan() -> None:
    assert EvaluationPlan.model_validate_json(PLAN.model_dump_json()) == PLAN
    fewer = PLAN.model_copy(update={"queries": QUERIES | {"case_1": ("q_1",)}})
    assert decide(POLICY, PLAN, []).plan_sha256 != decide(POLICY, fewer, []).plan_sha256


def members(**queries: tuple[str, ...]) -> SplitMembers:
    return SplitMembers(
        groups=("group_1",),
        patients=("patient_1",),
        template_families=("style_1",),
        cases=tuple(QUERIES),
        oracle_sha256=SHA_A,
        queries=queries,
    )


def test_the_split_manifest_gives_the_queries_of_the_plan() -> None:
    split = members(case_1=("q_1", "q_2", "q_3"), case_2=("q_4",))
    assert split.planned_queries() == QUERIES
    assert EvaluationPlan(**FIELDS, queries=split.planned_queries()) == PLAN
    assert EvaluationPlan(**FIELDS, queries=members().planned_queries()).queries == {}
