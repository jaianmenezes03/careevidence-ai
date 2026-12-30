"""A check can count only some queries, and choosing them can never hide or approve anything."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.errors import ValidationError
from careevidence.evaluation.contracts import MetricResult
from careevidence.evaluation.gate_policy import Check, Rule, load_policy
from careevidence.evaluation.gates import (
    CheckDecision,
    EvaluationPlan,
    GateStatus,
    Reason,
    decide,
)
from careevidence.evaluation.identity import canonical_sha256
from careevidence.evaluation.queries import QueryChannel, QueryFilter, QueryKind, QueryWording
from tests.evaluation.test_gate_queries import (
    FIELDS,
    PLAN,
    POLICY,
    QUERIES,
    RECALL,
    RECALL_OK,
    SCOPE_OK,
    check,
    members,
    policy,
    recall,
    retrieval,
    scored,
)

TEXT, STRUCTURED = QueryChannel.TEXT, QueryChannel.STRUCTURED
KINDS = {
    "q_1": QueryKind(wording=QueryWording.DESCRIPTION, channel=TEXT),
    "q_2": QueryKind(wording=QueryWording.PARAPHRASE, channel=TEXT),
    "q_3": QueryKind(wording=QueryWording.DESCRIPTION, channel=STRUCTURED),
    "q_4": QueryKind(wording=QueryWording.DESCRIPTION, channel=TEXT),
}
KIND_PLAN = EvaluationPlan(**FIELDS, queries=QUERIES, query_kinds=KINDS)
MAIN = QueryFilter(wording=QueryWording.DESCRIPTION, channel=TEXT)
PLAIN = {
    "metric_id": RECALL,
    "metric_version": 1,
    "scorer_version": "1",
    "scorer_config": {},
    "rule": "mean",
    "threshold": 0.6,
    "minimum_scored": 1,
}


def judged(
    chosen: QueryFilter | None,
    results: list[MetricResult],
    plan: EvaluationPlan = KIND_PLAN,
    rule: Rule = Rule.MEAN,
    **change: Any,
) -> CheckDecision:
    one = check(RECALL, rule, **({"threshold": 0.6, "queries": chosen} | change))
    return retrieval(decide(policy(one), plan, [*SCOPE_OK, *results]))


def test_only_the_named_queries_decide() -> None:
    good_main = recall(q_1=1.0, q_2=0.0, q_3=0.0, q_4=1.0)
    bad_main = recall(q_1=0.0, q_2=1.0, q_3=1.0, q_4=0.0)
    passed, failed = judged(MAIN, good_main), judged(MAIN, bad_main)
    assert (passed.status, passed.value, passed.planned) == (GateStatus.PASS, 1.0, 2)
    assert (failed.status, failed.value, failed.reason) == (
        GateStatus.FAIL,
        0.0,
        Reason.TARGET_MISSED,
    )
    # The queries left out came from the right scorer, so they are not reported as foreign.
    assert passed.other_scorers == 0
    # Every query: case 1 has 1/3 or 2/3, and case 2 has 1 or 0.
    assert judged(None, good_main).value == pytest.approx(2 / 3)
    assert judged(None, bad_main).value == pytest.approx(1 / 3)


@pytest.mark.parametrize(
    ("chosen", "value", "planned"),
    [
        (QueryFilter(wording=QueryWording.PARAPHRASE), 0.2, 1),
        (QueryFilter(channel=STRUCTURED), 0.4, 1),
        # Case 1 has (0.8 + 0.2) / 2, and case 2 has 1.
        (QueryFilter(channel=TEXT), 0.75, 3),
        # Case 1 has (0.8 + 0.4) / 2, and case 2 has 1.
        (QueryFilter(wording=QueryWording.DESCRIPTION), 0.8, 3),
    ],
)
def test_each_name_of_a_filter_works_alone(chosen: QueryFilter, value: float, planned: int) -> None:
    found = judged(chosen, recall(q_1=0.8, q_2=0.2, q_3=0.4, q_4=1.0))
    assert found.value == pytest.approx(value)
    assert (found.planned, found.queries) == (planned, chosen)


@pytest.mark.parametrize(("absent", "missing"), [("q_1", 1), ("q_4", 1), ("q_2", 0), ("q_3", 0)])
def test_a_missing_query_matters_to_the_checks_that_count_it(absent: str, missing: int) -> None:
    values = {query: 1.0 for query in KINDS if query != absent}
    found = judged(MAIN, recall(**values))
    assert found.missing == missing
    assert found.reason is (Reason.MISSING_RESULTS if missing else None)
    assert judged(None, recall(**values)).reason is Reason.MISSING_RESULTS


def test_errors_and_coverage_are_read_from_the_counted_queries() -> None:
    found = judged(MAIN, recall(q_1=1.0, q_2=1.0, q_3=1.0, q_4=None), minimum_scored=2)
    assert found.reason is Reason.TOO_FEW_SCORES
    assert sum(found.status_counts.values()) == 2


def test_a_perfect_rule_names_only_the_counted_queries() -> None:
    values = recall(q_1=0.5, q_2=0.5, q_3=1.0, q_4=1.0)
    found = judged(MAIN, values, rule=Rule.PERFECT, threshold=None)
    assert (found.reason, found.imperfect) == (Reason.NOT_PERFECT, ("q_1",))


NOTHING = QueryFilter(wording=QueryWording.IDENTIFIER)
WHOLE_CASES = [scored(RECALL, case_id, None, 1.0) for case_id in QUERIES]


@pytest.mark.parametrize(
    ("chosen", "plan", "results"),
    [
        (NOTHING, KIND_PLAN, RECALL_OK),
        (MAIN, PLAN, RECALL_OK),  # the plan does not say the kinds
        (MAIN, EvaluationPlan(**FIELDS), WHOLE_CASES),  # the plan has no queries
    ],
)
@pytest.mark.parametrize("rule", [Rule.MEAN, Rule.PERFECT])
def test_a_filter_without_a_planned_query_never_passes(
    chosen: QueryFilter, plan: EvaluationPlan, results: list[MetricResult], rule: Rule
) -> None:
    threshold = 0.6 if rule is Rule.MEAN else None
    found = judged(chosen, results, plan, rule, threshold=threshold)
    assert (found.status, found.reason) == (GateStatus.INCONCLUSIVE, Reason.NO_PLANNED_QUERY)
    assert (found.planned, found.value) == (0, None)


def test_a_result_outside_the_plan_is_refused_even_if_no_check_counts_it() -> None:
    with pytest.raises(ValidationError, match="do not belong"):
        judged(MAIN, [*RECALL_OK, scored(RECALL, "case_1", "q_9", 1.0)])


def test_a_filter_names_something_and_fits_its_metric() -> None:
    with pytest.raises(ValueError, match="names a wording or a channel"):
        QueryFilter()
    with pytest.raises(ValueError, match="only a metric scored by query"):
        check("scope.validity", Rule.PERFECT, queries=MAIN)


@pytest.mark.parametrize(
    "kinds",
    [
        {name: kind for name, kind in KINDS.items() if name != "q_4"},
        KINDS | {"q_9": KINDS["q_1"]},
    ],
)
def test_a_plan_gives_the_kind_of_every_query_and_no_other(kinds: dict[str, QueryKind]) -> None:
    with pytest.raises(ValueError, match="EvaluationPlan"):
        EvaluationPlan(**FIELDS, queries=QUERIES, query_kinds=kinds)
    with pytest.raises(ValueError, match="EvaluationPlan"):
        EvaluationPlan(**FIELDS, query_kinds=kinds)


def test_the_kinds_are_part_of_the_hash_and_their_absence_changes_nothing() -> None:
    assert EvaluationPlan.model_validate_json(KIND_PLAN.model_dump_json()) == KIND_PLAN
    old = {n: v for n, v in KIND_PLAN.model_dump(mode="json").items() if n != "query_kinds"}
    assert PLAN.model_dump(mode="json") == old
    assert decide(POLICY, PLAN, []).plan_sha256 == canonical_sha256(old)
    assert decide(POLICY, KIND_PLAN, []).plan_sha256 != canonical_sha256(old)


def test_a_check_without_a_filter_is_written_and_hashed_as_before() -> None:
    plain = check(RECALL, Rule.MEAN, threshold=0.6)
    assert plain.model_dump(mode="json") == PLAIN
    assert "queries" not in judged(None, RECALL_OK).model_dump(mode="json")
    narrow = check(RECALL, Rule.MEAN, threshold=0.6, queries=MAIN)
    assert policy(narrow).sha256() != policy(plain).sha256()
    assert Check.model_validate_json(narrow.model_dump_json()) == narrow


def test_a_policy_file_can_name_the_queries(tmp_path: Path) -> None:
    content = policy(check(RECALL, Rule.MEAN, threshold=0.6)).model_dump(mode="json")
    one = content["gates"][1]["checks"][0]
    path = tmp_path / "policy.yaml"
    one["queries"] = {"wording": "description", "channel": "text"}
    path.write_text(json.dumps(content), encoding="utf-8")
    assert load_policy(path).gates[1].checks[0].queries == MAIN
    for wrong in ({}, {"wording": "summary"}, {"answerable": True}):
        one["queries"] = wrong
        path.write_text(json.dumps(content), encoding="utf-8")
        with pytest.raises(ValidationError, match="Invalid gate policy"):
            load_policy(path)


def test_the_split_manifest_gives_the_kinds_of_the_plan() -> None:
    plain = members(case_1=("q_1", "q_2", "q_3"), case_2=("q_4",))
    split = type(plain).model_validate_json(
        json.dumps(
            plain.model_dump(mode="json")
            | {"query_kinds": {name: kind.model_dump(mode="json") for name, kind in KINDS.items()}}
        )
    )
    plan = EvaluationPlan(**FIELDS, queries=split.planned_queries(), query_kinds=split.query_kinds)
    assert plan == KIND_PLAN
    assert plain.query_kinds == {}


@pytest.mark.parametrize(
    "edit",
    [
        lambda kinds: kinds.pop("q_1"),
        lambda kinds: kinds.update(q_9={"wording": "description", "channel": "text"}),
        lambda kinds: kinds["q_1"].pop("channel"),
        lambda kinds: kinds["q_1"].update(wording="summary"),
        lambda kinds: kinds["q_1"].update(answerable=True),
    ],
)
def test_a_split_with_unclear_kinds_is_refused(edit: Callable[[dict[str, Any]], object]) -> None:
    split = members(case_1=("q_1", "q_2", "q_3"), case_2=("q_4",))
    kinds = {name: kind.model_dump(mode="json") for name, kind in KINDS.items()}
    edit(kinds)
    with pytest.raises(ValueError, match="SplitMembers"):
        type(split).model_validate_json(
            json.dumps(split.model_dump(mode="json") | {"query_kinds": kinds})
        )
