"""Several queries of one case are told apart, compared and never given extra weight."""

from __future__ import annotations

from typing import Any

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.comparison import ComparisonPlan, Estimate, compare
from careevidence.evaluation.contracts import CandidateExecution, CaseSubject, MetricResult, Task
from careevidence.evaluation.gate_policy import (
    Check,
    Gate,
    GatePolicy,
    PolicyStatus,
    Rule,
    Severity,
)
from careevidence.evaluation.gates import EvaluationPlan, decide
from careevidence.evaluation.identity import canonical_sha256, result_key
from careevidence.evaluation.results import ResultSet, case_mean
from careevidence.evaluation.scorers.retrieval import RelevanceLabel, score_retrieval
from tests.evaluation.builders import SHA_A, SHA_B, execution, result

PLAN = ComparisonPlan(minimum_clusters=6, comparisons=1, seed=7, resamples=1_000)
BASELINE = {"candidate_id": "candidate_baseline", "candidate_sha256": SHA_B}
CLUSTERS = {f"case_{number}": f"cluster_{number}" for number in range(1, 8)}


def search(**change: Any) -> CandidateExecution:
    return execution(**({"task": Task.RETRIEVAL, "output": None, "draft": None} | change))


def scored(case: int, query: str | None, value: float, **change: Any) -> MetricResult:
    subject = CaseSubject(
        kind="case", case_id=f"case_{case}", execution_id="execution_1", query_id=query
    )
    counts = {"value": value, "numerator": None, "denominator": None}
    return result(**({"subject": subject} | counts | change))


def test_a_result_carries_the_query_of_its_execution() -> None:
    label = RelevanceLabel("case_fixture_1", DatasetSplit.TRAIN, (), query_id="query_1")
    for found in score_retrieval(search(query_id="query_1"), label, k=3):
        assert isinstance(found.subject, CaseSubject)
        assert found.subject.query_id == "query_1"


@pytest.mark.parametrize("query_id", [None, "query_2"])
def test_a_label_of_another_query_is_refused(query_id: str | None) -> None:
    label = RelevanceLabel("case_fixture_1", DatasetSplit.TRAIN, (), query_id="query_1")
    with pytest.raises(ValidationError, match="another case"):
        score_retrieval(search(query_id=query_id), label, k=3)


def test_a_draft_answers_the_whole_case() -> None:
    with pytest.raises(ValueError, match="only a retrieval execution"):
        execution(query_id="query_1")


def test_two_queries_have_two_keys_and_a_case_keeps_the_key_it_had() -> None:
    keys = {result_key(scored(1, query, 1.0)) for query in (None, "query_1", "query_2")}
    assert len(keys) == 3
    old = scored(1, None, 1.0)
    fields = old.model_dump(mode="json", exclude={
        "schema_version", "split", "subject", "status", "value", "reason_code", "numerator",
        "denominator", "findings", "trace_id", "scoring_latency_ms", "scoring_cost_usd",
    })  # fmt: skip
    assert result_key(old) == canonical_sha256(fields | {"subject": ["case", "case_1"]})


def test_a_result_written_before_queries_existed_is_still_read() -> None:
    record = scored(1, None, 1.0)
    old = record.model_dump_json().replace(',"query_id":null', "")
    assert "query_id" not in old
    assert MetricResult.model_validate_json(old) == record


def test_the_mean_accepts_several_queries_of_one_case() -> None:
    first, second = scored(1, "query_1", 1.0), scored(1, "query_2", 0.0)
    assert case_mean([first, second, first]).value == 0.5


def test_one_query_with_two_outputs_is_refused() -> None:
    again = scored(1, "query_1", 1.0, output_sha256=SHA_B)
    with pytest.raises(ValidationError, match="two results"):
        case_mean([scored(1, "query_1", 1.0), again])


def test_whole_cases_and_queries_are_never_averaged_together() -> None:
    with pytest.raises(ValidationError, match="whole cases"):
        case_mean([scored(1, None, 1.0), scored(2, "query_1", 1.0)])


def test_queries_are_averaged_inside_their_case_and_repetitions_inside_their_query() -> None:
    # Cluster 1 has cases 1 and 7. Case 1 has a query that gains 1 in three runs and one that
    # gains 0 once, so it gains 0.5. Case 7 gains 0. The cluster gains 0.25, and the other five
    # gain 0. By result it would be 3 / 5, and by query 1 / 3.
    clusters = CLUSTERS | {"case_7": "cluster_1"}
    gains = [(1, "query_1", 1.0, run) for run in (1, 2, 3)] + [(1, "query_2", 0.0, 1)]
    gains += [(case, "query_1", 0.0, 1) for case in range(2, 8)]
    before = [scored(case, q, 0.0, repetition=run, **BASELINE) for case, q, _, run in gains]
    after = [scored(case, q, value, repetition=run) for case, q, value, run in gains]

    found = compare(before, after, clusters, PLAN)

    assert (found.clusters, found.pairs) == (6, 10)
    assert isinstance(found.outcome, Estimate)
    assert found.outcome.gain == pytest.approx(0.25 / 6)


def test_a_query_without_its_pair_is_refused() -> None:
    before = [scored(case, "query_1", 0.0, **BASELINE) for case in range(1, 8)]
    after = [scored(case, "query_1", 1.0) for case in range(1, 7)] + [scored(7, "query_2", 1.0)]
    with pytest.raises(ValidationError, match="no pair"):
        compare(before, after, CLUSTERS, PLAN)


def test_the_gates_refuse_a_query_instead_of_taking_it_for_its_case() -> None:
    check = Check(
        metric_id="citation.validity",
        metric_version=1,
        scorer_version="1",
        rule=Rule.PERFECT,
        minimum_scored=1,
    )
    gate = Gate(gate_id="G-CITATION", severity=Severity.HARD, required=True, checks=(check,))
    first = scored(1, "query_1", 1.0)
    policy = GatePolicy(
        schema_version=1,
        policy_id="fixture",
        version=1,
        status=PolicyStatus.FROZEN,
        release_split=DatasetSplit.TEST,
        gates=(gate,),
    )
    plan = EvaluationPlan(
        schema_version=1,
        origin=first.origin,
        dataset_version=first.dataset_version,
        split=first.split,
        candidate_id=first.candidate_id,
        candidate_sha256=SHA_A,
        cases=("case_1",),
        seeds=(7,),
        repetitions=1,
    )
    assert decide(policy, plan, [scored(1, None, 1.0)]).gates
    with pytest.raises(ValidationError, match="do not belong"):
        decide(policy, plan, [first])


def test_a_result_set_keeps_every_query() -> None:
    assert len(ResultSet([scored(1, "query_1", 1.0), scored(1, "query_2", 0.0)])) == 2
