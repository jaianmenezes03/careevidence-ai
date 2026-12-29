"""Schema validity of raw outputs checked by hand."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.errors import ValidationError
from careevidence.evaluation.contracts import Draft, ExecutionStatus, ResultStatus, Task
from careevidence.evaluation.scorers.schema import DRAFT_OUTPUT, OutputSchema, score_schema
from careevidence.evaluation.strict_json import parse_strict
from tests.evaluation.builders import execution

ROOT = Path(__file__).parents[2]
CASES = json.loads((ROOT / "evals/fixtures/schema_validity.json").read_bytes())["cases"]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_score_matches_the_hand_calculation(case: dict[str, Any]) -> None:
    result = score_schema(execution(output=case["output"], draft=None), DRAFT_OUTPUT)

    assert result.status is ResultStatus.SUCCESS
    assert result.value == (0 if case["findings"] else 1)
    assert [[f.item_id, f.reason_code] for f in result.findings] == case["findings"]


@pytest.mark.parametrize("case", [c for c in CASES if not c["findings"]], ids=lambda c: c["name"])
def test_a_valid_output_can_be_read_as_a_draft(case: dict[str, Any]) -> None:
    assert Draft.model_validate_json(case["output"])


@pytest.mark.parametrize("depth", [5_000, 200_000])
def test_deep_nesting_is_a_failure_of_the_output(depth: int) -> None:
    result = score_schema(execution(output="[" * depth + "]" * depth, draft=None), DRAFT_OUTPUT)
    assert (result.status, result.value) == (ResultStatus.SUCCESS, 0)


def test_nesting_too_deep_for_a_recursive_schema_is_a_failure_of_the_output() -> None:
    schema = OutputSchema("tree", 1, {"type": "array", "items": {"$ref": "#"}})
    results = [
        score_schema(execution(output="[" * depth + "]" * depth, draft=None), schema)
        for depth in (3, 2_000)
    ]
    assert [r.value for r in results] == [1, 0]


def test_the_strict_parser_has_one_kind_of_error() -> None:
    with pytest.raises(ValueError, match="too deep"):
        parse_strict("[" * 200_000)


def test_a_huge_number_is_a_failure_of_the_output() -> None:
    result = score_schema(execution(output="9" * 5_000, draft=None), DRAFT_OUTPUT)
    assert [f.reason_code for f in result.findings] == ["malformed_json"]


def test_findings_never_repeat_the_content() -> None:
    secret = "Alex Example"
    for output in (f"{{{secret}", json.dumps({"abstained": secret, secret: 1})):
        result = score_schema(execution(output=output, draft=None), DRAFT_OUTPUT)
        assert result.value == 0
        assert secret not in result.model_dump_json()


def test_a_long_path_still_gives_a_finding() -> None:
    key = "k" * 300
    schema = OutputSchema("map", 1, {"properties": {key: {"type": "string"}}})
    assert score_schema(execution(output=json.dumps({key: 1})), schema).value == 0


def test_the_schema_is_part_of_the_identity_of_the_score() -> None:
    schemas = [
        OutputSchema("answer", 1, {"type": "object"}),
        OutputSchema("answer", 2, {"type": "object"}),
        OutputSchema("other", 1, {"type": "object"}),
        OutputSchema("answer", 1, {"type": ["object", "null"]}),
    ]
    results = [score_schema(execution(), schema) for schema in schemas]
    assert len({r.scorer_config_sha256 for r in results}) == len(schemas)


@pytest.mark.parametrize(
    ("name", "version", "content"), [("", 1, {}), ("a", 0, {}), ("a", 1, {"type": "text"})]
)
def test_a_broken_schema_is_refused(name: str, version: int, content: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        OutputSchema(name, version, content)


def test_failed_candidate_is_an_error() -> None:
    failed = execution(status=ExecutionStatus.FAILED, failure_code="timeout")
    result = score_schema(failed, DRAFT_OUTPUT)
    assert (result.status, result.reason_code) == (ResultStatus.ERROR, "candidate_failed")


def test_a_retrieval_execution_is_refused() -> None:
    with pytest.raises(ValidationError):
        score_schema(execution(task=Task.RETRIEVAL, output=None, draft=None), DRAFT_OUTPUT)
