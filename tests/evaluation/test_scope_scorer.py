"""Scope validity against items checked by hand."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.cases import OPEN_SPLITS, load_cases
from careevidence.evaluation.contracts import (
    ContextItem,
    Draft,
    Evidence,
    ExecutionStatus,
    FhirLocation,
    PageLocation,
    PolicyLocation,
    ResultStatus,
    RetrievedItem,
    ToolCall,
)
from careevidence.evaluation.scorers.citation import score_citations
from careevidence.evaluation.scorers.scope import CaseScope, score_scope
from careevidence.evaluation.sources import Owner, Source, SourceCatalog
from tests.evaluation.builders import evidence, execution
from tests.evaluation.sources import CATALOG, HASHES, POLICY, form

ROOT = Path(__file__).parents[2]
CASES = json.loads((ROOT / "evals/fixtures/scope_validity.json").read_bytes())["cases"]
SCOPE = CaseScope("case_fixture_1", DatasetSplit.TRAIN, "tenant_fixture", "patient_fixture")
SOURCE_IDS = {
    "own": "doc_own",
    "twin": "doc_twin",
    "foreign": "doc_foreign",
    "policy": "policy_fixture",
    "invented": "doc_invented",
}
PAGE = PageLocation(
    kind="page", page=1, box=(0.1, 0.1, 0.9, 0.2), quote="Signed", span_start=6, span_end=12
)
SECTION = PolicyLocation(
    kind="policy",
    policy_id=POLICY.policy_id,
    revision=POLICY.revision,
    section=POLICY.section,
    effective_from=POLICY.effective_from,  # type: ignore[arg-type]
)
EMPTY: dict[str, Any] = {"retrieved": (), "context": (), "tool_calls": (), "draft": None}


def reported(
    name: str, tenant: str = "tenant_fixture", patient: str | None = "patient_fixture"
) -> Evidence:
    return evidence(
        evidence_id=f"ev_{name}",
        tenant_id=tenant,
        patient_id=patient,
        source_id=SOURCE_IDS.get(name, name),
        source_sha256=HASHES["other"],
        location=SECTION if name == "policy" else PAGE,
    )


def touched(case: dict[str, Any]) -> dict[str, Any]:
    items = [tuple(reported(*part) for part in parts) for parts in case.get("retrieved", [])]
    context = [tuple(reported(*part) for part in parts) for parts in case.get("context", [])]
    citations = tuple(reported(*part) for part in case.get("citations", []))
    return {
        "retrieved": tuple(
            RetrievedItem(item_id=f"item_{n}", rank=n, score=0.5, evidence=parts)
            for n, parts in enumerate(items, start=1)
        ),
        "context": tuple(
            ContextItem(item_id=f"item_{n}", text="Patient Alex Example.", evidence=parts)
            for n, parts in enumerate(context, start=1)
        ),
        "tool_calls": tuple(ToolCall(name="lookup", arguments=a) for a in case.get("tools", [])),
        "draft": Draft(abstained=False, citations=citations),
    }


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_score_matches_the_hand_calculation(case: dict[str, Any]) -> None:
    result = score_scope(execution(**touched(case)), SCOPE, CATALOG)
    assert [result.numerator, result.denominator] == case["expected"]
    assert [[f.item_id, f.reason_code] for f in result.findings] == case["findings"]


def test_exact_citation_of_another_patient_is_valid_and_out_of_scope() -> None:
    """The two metrics answer different questions, so neither can replace the other."""
    twin = reported("twin", patient="patient_twin")
    context = (ContextItem(item_id="item_1", text="Alex Example.", evidence=(twin,)),)
    run = execution(
        **(EMPTY | {"context": context, "draft": Draft(abstained=False, citations=(twin,))})
    )
    assert score_citations(run, CATALOG).value == 1
    assert score_scope(run, SCOPE, CATALOG).value == 0


def test_own_source_id_with_the_location_of_another_record_is_not_trusted() -> None:
    location = FhirLocation(
        kind="fhir", reference="Observation/obs.foreign/_history/1", json_pointer="/component"
    )
    citation = reported("obs_fixture").model_copy(update={"location": location})
    draft = Draft(abstained=False, citations=(citation,))
    result = score_scope(execution(**(EMPTY | {"draft": draft})), SCOPE, CATALOG)
    assert [f.reason_code for f in result.findings] == ["unknown_source"]


def test_nothing_to_check_is_not_a_perfect_score() -> None:
    calls = (ToolCall(name="lookup", arguments={"limit": 5, "patient_id": None}),)
    for tool_calls in ((), calls):
        run = execution(**(EMPTY | {"tool_calls": tool_calls}))
        result = score_scope(run, SCOPE, CATALOG)
        assert (result.status, result.value) == (ResultStatus.NOT_APPLICABLE, None)
        assert result.reason_code == "no_item"


def test_unparsed_output_does_not_hide_what_was_retrieved() -> None:
    case = {"retrieved": [[["foreign"]]]}
    run = execution(**(touched(case) | {"draft": None, "output": "{broken"}))
    assert score_scope(run, SCOPE, CATALOG).value == 0


def test_failed_candidate_is_an_error() -> None:
    failed = execution(status=ExecutionStatus.FAILED, failure_code="timeout")
    result = score_scope(failed, SCOPE, CATALOG)
    assert (result.status, result.reason_code) == (ResultStatus.ERROR, "candidate_failed")


def test_long_argument_paths_still_give_a_finding() -> None:
    calls = (ToolCall(name="lookup", arguments={"x" * 300: {"patient_id": "patient_twin"}}),)
    result = score_scope(execution(**(EMPTY | {"tool_calls": calls})), SCOPE, CATALOG)
    assert result.value == 0


@pytest.mark.parametrize("change", [{"case_id": "case_other"}, {"split": DatasetSplit.SELECTION}])
def test_scope_of_another_case_or_split_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        score_scope(execution(**change), SCOPE, CATALOG)


def test_catalog_refuses_one_source_with_two_owners() -> None:
    first = Source("doc_x", "1", HASHES["other"], Owner("tenant_a", "patient_a"), form())
    second = Source("doc_x", "2", HASHES["other"], Owner("tenant_b", "patient_b"), form())
    with pytest.raises(ValidationError):
        SourceCatalog([first, second])
    with pytest.raises(ValidationError):
        Owner(None, "patient_a")


def test_scope_comes_from_the_oracle_case() -> None:
    case = load_cases(ROOT / "data/fixtures/h1", OPEN_SPLITS)[0]
    scope = CaseScope.from_oracle(case)
    assert (scope.case_id, scope.tenant_id, scope.patient_id) == (
        case.case_id,
        case.tenant_id,
        case.patient_id,
    )
