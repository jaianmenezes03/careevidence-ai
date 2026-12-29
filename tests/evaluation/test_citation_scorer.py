"""Citation validity against citations checked by hand."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from careevidence.evaluation.contracts import (
    CandidateExecution,
    ContextItem,
    Draft,
    Evidence,
    ExecutionStatus,
    ResultStatus,
    Task,
)
from careevidence.evaluation.scorers.citation import score_citations
from careevidence.evaluation.sources import Source, SourceCatalog, has_value_at
from tests.evaluation.builders import execution
from tests.evaluation.sources import CATALOG, HASHES, SIGNED, SOURCES

ROOT = Path(__file__).parents[2]
FIXTURE = json.loads((ROOT / "evals/fixtures/citation_validity.json").read_bytes())


def read(name: str, change: dict[str, Any] | None = None, **location: Any) -> Evidence:
    """Build delivered evidence by name, with some fields changed."""
    base = FIXTURE["delivered"][name]
    fields = {"tenant_id": "tenant_fixture", "patient_id": "patient_fixture"} | base
    fields |= {"location": base["location"] | location} | (change or {})
    fields["source_sha256"] = HASHES[fields.pop("hash")]
    return Evidence.model_validate_json(json.dumps(fields))


def cited(citations: list[Evidence], delivered: list[Evidence]) -> CandidateExecution:
    context = tuple(
        ContextItem(item_id=f"chunk_{number}", text="Delivered.", evidence=(evidence,))
        for number, evidence in enumerate(delivered, start=1)
    )
    draft = Draft(abstained=False, citations=tuple(citations))
    return execution(context=context, draft=draft)


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda case: case["name"])
def test_score_matches_the_hand_calculation(case: dict[str, Any]) -> None:
    citations = [
        read(entry["cite"], entry.get("change"), **entry.get("location", {}))
        for entry in case["citations"]
    ]
    delivered = (
        citations if case.get("deliver_changed") else [read(n) for n in FIXTURE["delivered"]]
    )
    result = score_citations(cited(citations, delivered), CATALOG)

    assert [result.numerator, result.denominator] == case["expected"]
    assert [[f.item_id, f.reason_code] for f in result.findings] == case["findings"]


def test_draft_without_citations_is_not_a_perfect_score() -> None:
    result = score_citations(cited([], [read("text")]), CATALOG)
    assert (result.status, result.value) == (ResultStatus.NOT_APPLICABLE, None)
    assert result.reason_code == "no_citation"


def test_retrieval_has_no_citation_to_score() -> None:
    retrieval = execution(task=Task.RETRIEVAL, output=None, draft=None)
    assert score_citations(retrieval, CATALOG).status is ResultStatus.NOT_APPLICABLE


def test_output_that_was_not_parsed_is_not_a_draft_without_citations() -> None:
    result = score_citations(execution(output="{broken", draft=None), CATALOG)
    assert (result.status, result.reason_code) == (ResultStatus.ERROR, "output_not_parsed")


def test_failed_candidate_is_an_error() -> None:
    failed = execution(status=ExecutionStatus.FAILED, failure_code="timeout")
    result = score_citations(failed, CATALOG)
    assert (result.status, result.reason_code) == (ResultStatus.ERROR, "candidate_failed")


def test_evidence_retrieved_but_not_delivered_cannot_be_cited() -> None:
    evidence = read("text")
    item = execution().retrieved[0].model_copy(update={"evidence": (evidence,)})
    draft = Draft(abstained=False, citations=(evidence,))
    result = score_citations(execution(retrieved=(item,), context=(), draft=draft), CATALOG)
    assert [f.reason_code for f in result.findings] == ["not_delivered"]


def test_citation_may_match_any_evidence_delivered_under_its_id() -> None:
    old = read("text", {"source_version": "1", "hash": "form_v1"})
    assert score_citations(cited([read("text")], [old, read("text")]), CATALOG).value == 1


def test_a_document_can_be_cited_by_page_and_by_resource() -> None:
    """One ID and version can name the attachment and the resource, each with its own hash."""
    resource = next(s for s in SOURCES if s.source_id == "obs_fixture")
    page = next(s for s in SOURCES if s.source_id == "doc_own")
    both = SourceCatalog(
        [resource, Source("obs_fixture", "1", page.sha256, page.owner, page.content)]
    )
    as_page = read("text", {"source_id": "obs_fixture", "source_version": "1", "hash": "other"})
    crossed = read("fhir", {"evidence_id": "ev_crossed", "hash": "other"})
    result = score_citations(
        cited([as_page, read("fhir"), crossed], [as_page, read("fhir"), crossed]), both
    )
    assert [[f.item_id, f.reason_code] for f in result.findings] == [
        ["ev_crossed", "wrong_location"]
    ]


@given(start=st.integers(-40, 40), end=st.integers(-40, 40))
def test_only_the_exact_span_of_the_quote_is_valid(start: int, end: int) -> None:
    quote = "Signed by Dr. Example"
    evidence = read("text", span_start=start, span_end=end)
    valid = score_citations(cited([evidence], [evidence]), CATALOG).value == 1
    assert valid == ((start, end) == (SIGNED.index(quote), SIGNED.index(quote) + len(quote)))


@pytest.mark.parametrize(
    ("pointer", "found"),
    [
        ("/a/0", True),
        ("/a/1", True),
        ("/a/2", False),
        ("/a/00", False),
        ("/a/-1", False),
        ("/a/-", False),
        ("/x~1y", True),
        ("/m~0n", True),
        ("/m~n", False),
        ("/a/0/z", False),
        ("a", False),
        ("", False),
    ],
)
def test_json_pointer_follows_the_standard(pointer: str, found: bool) -> None:
    assert has_value_at({"a": ["p", None], "x/y": 1, "m~n": 2}, pointer) is found
