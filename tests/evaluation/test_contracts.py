"""States the evaluation records must refuse."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError as PydanticValidationError

from careevidence.domain.errors import ValidationError
from careevidence.evaluation import schemas
from careevidence.evaluation.contracts import (
    CandidateExecution,
    ExecutionStatus,
    Finding,
    ResultStatus,
    RetrievedItem,
    SetSubject,
    Task,
    ToolCall,
)
from careevidence.evaluation.metrics import CATALOG, MetricCatalog
from tests.evaluation.builders import SHA_A, evidence, execution, manifest, result, unscored

SCHEMA_DIRECTORY = Path(__file__).parents[2] / "evals" / "schemas"
UNSCORED = [ResultStatus.ERROR, ResultStatus.SKIPPED, ResultStatus.NOT_APPLICABLE]


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf"), -0.01, 1.01])
def test_value_outside_the_metric_range_is_refused(value: float) -> None:
    with pytest.raises(PydanticValidationError):
        result(value=value, numerator=None, denominator=None)


@pytest.mark.parametrize(
    "change",
    [
        {"value": None, "numerator": None, "denominator": None},
        {"reason_code": "extra_reason"},
        {"numerator": 1.0, "denominator": None},
        {"numerator": 0.0, "denominator": 0.0, "value": 0.0},
        {"numerator": 2.0, "denominator": 2.0},
        {"metric_id": "citation.unknown"},
        {"metric_version": 2},
        {"unknown_field": 1},
        {"schema_version": 2},
        {"value": "0.5"},
        {"subject": SetSubject(kind="set", members_sha256=SHA_A, size=3)},
        {"scoring_cost_usd": -1.0},
    ],
)
def test_inconsistent_score_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(PydanticValidationError):
        result(**change)


@pytest.mark.parametrize("status", UNSCORED)
def test_missing_score_needs_a_reason_and_never_has_a_number(status: ResultStatus) -> None:
    assert unscored(status).value is None
    with pytest.raises(PydanticValidationError):
        result(status=status, value=None, numerator=None, denominator=None)
    for change in (
        {"value": 0.0},
        {"numerator": 0.0, "denominator": 1.0},
        {"findings": (Finding(reason_code="wrong_tenant", item_id="ev_1"),)},
    ):
        with pytest.raises(PydanticValidationError):
            unscored(status, **change)


def test_metric_that_always_applies_cannot_be_not_applicable() -> None:
    with pytest.raises(PydanticValidationError):
        unscored(ResultStatus.NOT_APPLICABLE, metric_id="schema.validity")


@given(numerator=st.integers(0, 50), denominator=st.integers(1, 50))
def test_value_always_agrees_with_its_counts(numerator: int, denominator: int) -> None:
    ratio = numerator / denominator
    counts = {"numerator": float(numerator), "denominator": float(denominator)}
    if ratio <= 1:
        assert result(value=ratio, **counts).value == ratio
    with pytest.raises(PydanticValidationError):
        result(value=ratio / 2 + 0.6, **counts)


@pytest.mark.parametrize(
    "change",
    [
        {"status": ExecutionStatus.FAILED},
        {"failure_code": "timeout"},
        {"output": None},
        {"output": None, "draft": None},
        {"output": None, "status": ExecutionStatus.FAILED, "failure_code": "timeout"},
        {"output": None, "task": Task.RETRIEVAL},
        {"task": Task.RETRIEVAL},
        {"repetition": 0},
        {"latency_ms": float("inf")},
        {"candidate": None},
    ],
)
def test_inconsistent_execution_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(PydanticValidationError):
        execution(**change)


def test_failed_malformed_and_retrieval_only_executions_are_representable() -> None:
    failed = execution(
        status=ExecutionStatus.FAILED, failure_code="timeout", output=None, draft=None
    )
    assert failed.failure_code == "timeout"
    assert execution(output="not json", draft=None).draft is None
    assert execution(task=Task.RETRIEVAL, output=None, draft=None).output is None


@pytest.mark.parametrize("ranks", [(2,), (1, 1), (2, 1), (1, 3)])
def test_retrieved_items_must_be_in_rank_order(ranks: tuple[int, ...]) -> None:
    items = tuple(
        RetrievedItem(item_id=f"chunk_{i}", rank=rank, score=0.5, evidence=(evidence(),))
        for i, rank in enumerate(ranks)
    )
    with pytest.raises(PydanticValidationError):
        execution(retrieved=items)


def test_wrong_scope_is_kept_for_the_scorer_to_judge() -> None:
    foreign = evidence(tenant_id="tenant_other", patient_id="patient_other")
    item = RetrievedItem(item_id="chunk_1", rank=1, score=0.5, evidence=(foreign,))
    assert execution(retrieved=(item,)).retrieved[0].evidence[0].tenant_id == "tenant_other"


def test_non_finite_tool_argument_is_refused() -> None:
    with pytest.raises(PydanticValidationError):
        ToolCall(name="search", arguments={"nested": [float("nan")]})


def test_content_stays_out_of_repr_and_errors() -> None:
    secret = "Fictional chart text"  # a marker, not a credential
    record = execution(output=secret, tool_calls=(ToolCall(name="t", arguments={"q": secret}),))
    assert secret not in repr(record)
    with pytest.raises(PydanticValidationError) as caught:
        execution(output=secret, seed=secret)
    assert secret not in str(caught.value)


def test_records_round_trip_through_json() -> None:
    record = execution()
    assert CandidateExecution.model_validate_json(record.model_dump_json()) == record
    assert manifest().model_revision is None


def test_committed_schemas_match_the_code() -> None:
    expected = schemas.render_schemas()
    committed = {path.name: path.read_bytes() for path in SCHEMA_DIRECTORY.glob("*.json")}
    assert committed == expected, "Run: uv run python -m careevidence.evaluation.schemas"


def test_changed_metric_definition_needs_a_new_version(tmp_path: Path) -> None:
    schemas.export_schemas(tmp_path, CATALOG)
    schemas.export_schemas(tmp_path, CATALOG)
    first, *others = CATALOG.definitions
    changed = replace(first, definition="Something else")
    before = (tmp_path / schemas.CATALOG_FILE).read_bytes()

    for catalog in (MetricCatalog((changed, *others)), MetricCatalog(tuple(others))):
        with pytest.raises(ValidationError, match="new version"):
            schemas.export_schemas(tmp_path, catalog)
    assert (tmp_path / schemas.CATALOG_FILE).read_bytes() == before

    schemas.export_schemas(tmp_path, MetricCatalog((first, replace(changed, version=2), *others)))
    entries = json.loads((tmp_path / schemas.CATALOG_FILE).read_bytes())["metrics"]
    assert len(entries) == len(CATALOG.definitions) + 1


def test_catalog_refuses_a_repeated_metric_version() -> None:
    first = CATALOG.definitions[0]
    with pytest.raises(ValidationError):
        MetricCatalog((first, first))
