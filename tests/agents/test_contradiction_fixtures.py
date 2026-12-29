"""The hand-written contradictions are consistent, and the labeler of H1 agrees with them."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from careevidence.agents.planning.decompose import decompose
from careevidence.agents.planning.model import RequirementPlan
from careevidence.domain.dataset import ExpectedRequirement, GoldEvidence
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import RECORDED_AT_URL, FhirReference
from careevidence.ingestion import oracle
from careevidence.ingestion.corpus import CorpusBundle, state_at
from careevidence.ingestion.policies import load_policy_registry

ROOT = Path(__file__).parents[2]
CASES: dict[str, dict[str, Any]] = {
    case["id"]: case
    for case in json.loads(
        (Path(__file__).parent / "fixtures" / "contradictions.json").read_text("utf-8")
    )["cases"]
}
POLICIES = load_policy_registry(ROOT / "data" / "policies")
TEXT_PATH = "$.content[0].attachment.data"
# The H1 labeler reads one claim for each document, so it cannot express this case.
ONE_SOURCE = "one-form-that-disagrees-with-itself"

every_case = pytest.mark.parametrize("case", CASES.values(), ids=CASES)


def statements(case: dict[str, Any]) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    """Return the source and the statement of each evidence ID."""
    pairs = [(s, item) for s in case["sources"] for item in s["statements"]]
    found = {item["evidence_id"]: (source, item) for source, item in pairs}
    assert len(found) == len(pairs), "Evidence IDs must be unique."
    return found


def expected(case: dict[str, Any], status: RequirementStatus) -> ExpectedRequirement:
    sources = statements(case)
    return ExpectedRequirement(
        case["requirement"],
        status,
        tuple(
            GoldEvidence(name, FhirReference.parse(sources[name][0]["reference"]), TEXT_PATH)
            for name in case["expected"]["evidence"]
        ),
    )


def as_resource(source: dict[str, Any]) -> dict[str, Any]:
    """Write the fields that the H1 labeler reads."""
    reference = FhirReference.parse(source["reference"])
    (statement,) = source["statements"]
    resource = {
        "resourceType": reference.resource_type.value,
        "id": reference.resource_id,
        "meta": {"versionId": reference.version},
        "extension": [{"url": RECORDED_AT_URL, "valueInstant": source["recorded_at"]}],
        "status": source["status"],
        "type": {"coding": [{"code": source["code"]}]},
        "date": source["effective_at"],
        "description": f"Form: {statement['service']}",
        "context": {"related": [{"reference": source["request"]}]},
    }
    return resource | ({"authenticator": {}} if source["signed"] else {})


def leaves(value: Any, path: str = "") -> Iterator[tuple[str, Any]]:
    if isinstance(value, dict | list):
        items = value.items() if isinstance(value, dict) else enumerate(value)
        for key, item in items:
            yield from leaves(item, f"{path}.{key}" if path else str(key))
    else:
        yield path, value


@every_case
def test_label_follows_the_rule_of_two_sources(case: dict[str, Any]) -> None:
    status = RequirementStatus(case["expected"]["status"])
    label = expected(case, status)  # refuses a contradiction with one source
    if status is RequirementStatus.CONTRADICTORY:
        services = {statements(case)[e.evidence_id][1]["service"] for e in label.gold_evidence}
        assert len(services) > 1


def test_one_source_can_never_be_labeled_a_contradiction() -> None:
    case = CASES[ONE_SOURCE]
    assert len({item["service"] for _, item in statements(case).values()}) == 2
    assert case["expected"]["status"] == "UNVERIFIED"
    with pytest.raises(ValidationError, match="2 sources"):
        expected(case, RequirementStatus.CONTRADICTORY)


@pytest.mark.parametrize("name", [name for name in CASES if name != ONE_SOURCE])
def test_the_labeler_of_h1_gives_the_same_answer(name: str) -> None:
    """It was written before these cases, from the same policies."""
    case = CASES[name]
    as_of = datetime.fromisoformat(case["as_of"])
    revision = POLICIES.resolve(case["policy"], as_of)
    assert revision is not None
    assert revision.revision == case["revision"]
    (requirement,) = (r for r in revision.requirements if r.requirement_id == case["requirement"])
    own = tuple(as_resource(s) for s in case["sources"] if s["patient"] == case["patient"])
    review = oracle.Review(
        request_reference=case["request"],
        encounter={"reference": "Encounter/enc.fix"},  # no source names it, only the request
        service=case["service"],
        requested_at=datetime.fromisoformat(case["requested_at"]),
        records=state_at(CorpusBundle("tenant_fix", case["patient"], own), as_of),
    )
    label = oracle._label(review, requirement, "ev")
    wanted = expected(case, RequirementStatus(case["expected"]["status"]))
    assert label.status is wanted.status
    assert {e.reference for e in label.gold_evidence} == {e.reference for e in wanted.gold_evidence}


@every_case
def test_the_plan_of_h4_asks_for_the_requirement(case: dict[str, Any]) -> None:
    plan = decompose(
        POLICIES.get(case["policy"]),
        requested_at=datetime.fromisoformat(case["requested_at"]),
        as_of=datetime.fromisoformat(case["as_of"]),
    )
    assert isinstance(plan, RequirementPlan)
    questions = [q for q in plan.questions if q.requirement_id == case["requirement"]]
    assert questions
    evidence = [statements(case)[name][0] for name in case["expected"]["evidence"]]
    assert {source["code"] for source in evidence} <= {q.record_code for q in questions}


@every_case
def test_each_quote_is_found_once_and_the_text_gives_no_label_away(case: dict[str, Any]) -> None:
    for source, item in statements(case).values():
        assert source["text"].count(item["quote"]) == 1
        assert item["service"] in item["quote"]
    for source in case["sources"]:
        text = source["text"].lower()
        assert not [w for w in ("contradict", "conflict", "missing", "ev_fix", "fix_") if w in text]


@pytest.mark.parametrize("name", [name for name, case in CASES.items() if case["base"]])
def test_a_near_miss_differs_from_its_base_only_where_it_says(name: str) -> None:
    case = CASES[name]
    ours, base = (
        dict(leaves({k: v for k, v in c.items() if k not in {"id", "why", "base", "changes"}}))
        for c in (case, CASES[case["base"]])
    )
    changed = {path for path in ours.keys() | base.keys() if ours.get(path) != base.get(path)}
    changed = {path for path in changed if not path.startswith("expected.")}
    declared = case["changes"]
    assert declared
    assert all(any(p == d or p.startswith(f"{d}.") for d in declared) for p in changed)
    assert all(any(p == d or p.startswith(f"{d}.") for p in changed) for d in declared)


def test_every_result_is_covered_and_no_h1_patient_is_reused() -> None:
    assert {case["expected"]["status"] for case in CASES.values()} == set(RequirementStatus)
    patients = {s["patient"] for case in CASES.values() for s in case["sources"]}
    assert patients == {"patient_fix_01", "patient_fix_02"}
