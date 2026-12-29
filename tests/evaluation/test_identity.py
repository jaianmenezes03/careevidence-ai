"""Stable identity of scores, and result sets that never hide a disagreement."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.contracts import (
    CandidateExecution,
    CaseSubject,
    Finding,
    MetricResult,
    Origin,
    ResultStatus,
    ToolCall,
)
from careevidence.evaluation.identity import (
    candidate_sha256,
    canonical_sha256,
    output_sha256,
    result_key,
    set_subject,
)
from careevidence.evaluation.results import ResultSet, read_jsonl, write_jsonl
from tests.evaluation.builders import SHA_B, evidence, execution, manifest, result, unscored


def test_order_of_keys_does_not_change_a_hash() -> None:
    assert canonical_sha256({"a": 1, "b": {"c": 2, "d": 3}}) == canonical_sha256(
        {"b": {"d": 3, "c": 2}, "a": 1}
    )
    calls = (ToolCall(name="get_policy", arguments={"a": [2], "b": 1}),)
    assert output_sha256(execution(tool_calls=calls)) == output_sha256(execution())


KEY_CHANGES: list[dict[str, Any]] = [
    {"origin": Origin.MEASURED},
    {"dataset_version": "fixtures-2"},
    {"subject": CaseSubject(kind="case", case_id="case_2", execution_id="execution_1")},
    {"candidate_id": "other"},
    {"candidate_sha256": SHA_B},
    {"output_sha256": SHA_B},
    {"seed": 8},
    {"repetition": 2},
    {"metric_id": "scope.validity"},
    {"scorer_engine": "other"},
    {"scorer_version": "2"},
    {"scorer_config_sha256": SHA_B},
    {"judge_model_revision": "judge-1"},
    {"judge_prompt_sha256": SHA_B},
]
NOT_IN_KEY: list[dict[str, Any]] = [
    {"subject": CaseSubject(kind="case", case_id="case_fixture_1", execution_id="execution_2")},
    {"trace_id": "trace_2"},
    {"scoring_latency_ms": 3.0},
    {"scoring_cost_usd": 0.1},
]


def test_each_identity_field_changes_the_key() -> None:
    records = [result(), *(result(**change) for change in KEY_CHANGES)]
    # Only version 1 is in the catalog, so the next version skips validation here.
    records.append(result().model_copy(update={"metric_version": 2}))
    assert len({result_key(record) for record in records}) == len(KEY_CHANGES) + 2


@pytest.mark.parametrize("change", NOT_IN_KEY)
def test_operational_fields_do_not_change_the_key(change: dict[str, Any]) -> None:
    assert result_key(result(**change)) == result_key(result())


def test_every_field_of_a_result_is_classified() -> None:
    """A new field must be placed in the key, the outcome or the operational data."""
    outcome = {"status", "value", "reason_code", "numerator", "denominator", "findings"}
    constant = {"schema_version", "metric_version", "split"}
    listed = {name for change in [*KEY_CHANGES, *NOT_IN_KEY] for name in change}
    assert listed | outcome | constant == set(MetricResult.model_fields)


@pytest.mark.parametrize(
    "change",
    [
        {"output": "[]"},
        {"draft": None},
        {"retrieved": ()},
        {"context": ()},
        {"tool_calls": ()},
    ],
)
def test_output_hash_covers_everything_a_scorer_reads(change: dict[str, Any]) -> None:
    assert output_sha256(execution(**change)) != output_sha256(execution())


def test_output_hash_ignores_when_and_how_it_ran() -> None:
    again = execution(execution_id="execution_2", trace_id="t", seed=8, latency_ms=9.0)
    assert output_sha256(again) == output_sha256(execution())


def test_any_revision_changes_the_candidate_hash() -> None:
    assert candidate_sha256(manifest(model_revision="m2")) != candidate_sha256(manifest())


def test_set_identity_ignores_order_and_refuses_repeats() -> None:
    assert set_subject(["case_2", "case_1"]) == set_subject(["case_1", "case_2"])
    assert set_subject(["case_1"]) != set_subject(["case_1", "case_2"])
    for members in ([], ["case_1", "case_1"]):
        with pytest.raises(ValidationError):
            set_subject(members)


def test_repeated_result_adds_no_row() -> None:
    results = ResultSet([result()])
    assert results.add(result(scoring_latency_ms=9.0)) is False
    assert list(results) == [result()]


@pytest.mark.parametrize(
    "other",
    [
        result(value=1.0, numerator=2.0),
        result(findings=(Finding(reason_code="wrong_tenant", item_id="ev_1"),)),
        result(split=DatasetSplit.SELECTION),
        unscored(ResultStatus.NOT_APPLICABLE, "no_citation"),
    ],
)
def test_conflicting_result_fails_and_changes_nothing(other: MetricResult) -> None:
    results = ResultSet([result()])
    with pytest.raises(ValidationError, match="conflict"):
        results.add(other)
    assert list(results) == [result()]


@pytest.mark.parametrize("status", [ResultStatus.ERROR, ResultStatus.SKIPPED])
def test_retry_completes_a_missing_score_in_any_order(status: ResultStatus) -> None:
    missing, scored = unscored(status), result()
    for order in ([missing, scored], [scored, missing]):
        assert list(ResultSet(order)) == [scored]


def test_simulated_and_measured_results_never_share_a_set() -> None:
    results = ResultSet([result()])
    with pytest.raises(ValidationError, match="origin"):
        results.add(result(origin=Origin.MEASURED))


def test_counts_report_every_status() -> None:
    results = ResultSet([result(), unscored(ResultStatus.ERROR, seed=9)])
    assert results.status_counts() == {
        ResultStatus.SUCCESS: 1,
        ResultStatus.ERROR: 1,
        ResultStatus.NOT_APPLICABLE: 0,
        ResultStatus.SKIPPED: 0,
    }


def test_jsonl_round_trip_keeps_unusual_text(tmp_path: Path) -> None:
    path = tmp_path / "executions.jsonl"
    records = (execution(output="line\u2028separator\nação"), execution(seed=8))
    write_jsonl(path, records)
    assert read_jsonl(path, CandidateExecution) == records
    assert path.read_bytes().count(b"\n") == 2
    write_jsonl(path, ())
    assert read_jsonl(path, CandidateExecution) == ()


def test_damaged_jsonl_is_refused_with_its_line(tmp_path: Path) -> None:
    path = tmp_path / "results.jsonl"
    good = result().model_dump_json()
    bad_lines = [
        good[:-5],
        "",
        "[]",
        good.replace('"seed":7', '"seed":7,"seed":8'),
        good.replace('"value":0.5', '"value":NaN'),
        good.replace('"schema_version":1,', ""),
        "[" * 100_000,
    ]
    for bad in bad_lines:
        assert bad != good
        path.write_text(f"{good}\n{bad}\n", encoding="utf-8")
        with pytest.raises(ValidationError, match="line 2"):
            read_jsonl(path, MetricResult)
    path.write_bytes(good.encode() + b"\n\xff\n")
    with pytest.raises(ValidationError, match="line 2"):
        read_jsonl(path, MetricResult)
    path.write_text(good, encoding="utf-8")
    with pytest.raises(ValidationError, match="truncated"):
        read_jsonl(path, MetricResult)


def test_equal_instants_have_one_hash() -> None:
    def policy(moment: str) -> str:
        payload = evidence().model_dump(mode="json")
        payload["location"] = {
            "kind": "policy",
            "policy_id": "fictional-policy-fixture",
            "revision": "v1",
            "section": "1",
            "effective_from": moment,
        }
        body = execution().model_dump(mode="json")
        body["draft"]["citations"] = [payload]
        return output_sha256(CandidateExecution.model_validate_json(json.dumps(body)))

    assert policy("2026-01-01T00:00:00Z") == policy("2025-12-31T21:00:00-03:00")
