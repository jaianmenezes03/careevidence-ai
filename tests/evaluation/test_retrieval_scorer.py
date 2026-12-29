"""Retrieval metrics against rankings scored by hand."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from careevidence.domain.dataset import (
    DatasetSplit,
    ExpectedRequirement,
    GoldEvidence,
    OracleCase,
)
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import FhirReference
from careevidence.evaluation.cases import OPEN_SPLITS, load_cases
from careevidence.evaluation.contracts import (
    CandidateExecution,
    Evidence,
    ExecutionStatus,
    FhirLocation,
    MetricResult,
    PageLocation,
    PolicyLocation,
    ResultStatus,
    RetrievedItem,
    Task,
)
from careevidence.evaluation.scorers.retrieval import (
    EvidenceNeed,
    RelevanceLabel,
    SourceTarget,
    label_from_oracle,
    score_retrieval,
    target_of,
)
from tests.evaluation.builders import evidence, execution

ROOT = Path(__file__).parents[2]
CASES = json.loads((ROOT / "evals/fixtures/retrieval_metrics.json").read_bytes())["cases"]
RECALL = "retrieval.recall_at_k"
RECIPROCAL_RANK = "retrieval.reciprocal_rank"
NDCG = "retrieval.ndcg_at_k"


def source(letter: str, **change: Any) -> Evidence:
    location = FhirLocation(
        kind="fhir",
        reference=f"DocumentReference/doc.{letter}/_history/1",
        json_pointer="/content/0/attachment/data",
    )
    return evidence(**({"location": location} | change))


def ranked(ranking: list[list[str]], **change: Any) -> CandidateExecution:
    items = tuple(
        RetrievedItem(
            item_id=f"chunk_{rank}",
            rank=rank,
            score=0.5,
            evidence=tuple(source(letter) for letter in letters),
        )
        for rank, letters in enumerate(ranking, start=1)
    )
    fields = {"task": Task.RETRIEVAL, "output": None, "draft": None, "retrieved": items}
    return execution(**(fields | change))


def label(needs: dict[str, list[list[str]]]) -> RelevanceLabel:
    return RelevanceLabel(
        case_id="case_fixture_1",
        split=DatasetSplit.TRAIN,
        needs=tuple(
            EvidenceNeed(
                need_id,
                tuple(frozenset(target_of(source(letter)) for letter in s) for s in alternatives),
            )
            for need_id, alternatives in needs.items()
        ),
    )


def by_metric(results: tuple[MetricResult, ...]) -> dict[str, MetricResult]:
    return {result.metric_id: result for result in results}


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_scores_match_the_hand_calculation(case: dict[str, Any]) -> None:
    scores = by_metric(score_retrieval(ranked(case["ranking"]), label(case["needs"]), k=case["k"]))

    recall, ndcg = scores[RECALL], scores[NDCG]
    assert [recall.numerator, recall.denominator] == case["recall"]
    assert scores[RECIPROCAL_RANK].value == pytest.approx(case["reciprocal_rank"])
    assert [ndcg.numerator, ndcg.denominator] == pytest.approx(case["ndcg"], abs=1e-5)
    assert {f.item_id: f.reason_code for f in recall.findings} == case["findings"]


def test_query_with_no_answer_is_never_a_zero() -> None:
    for ranking in ([], [["A"]]):
        for result in score_retrieval(ranked(ranking), label({}), k=3):
            assert result.status is ResultStatus.NOT_APPLICABLE
            assert (result.value, result.reason_code) == (None, "no_relevant_evidence")


@pytest.mark.parametrize("needs", [{}, {"need_a": [["A"]]}])
def test_failed_candidate_is_an_error_even_without_an_answer(
    needs: dict[str, list[list[str]]],
) -> None:
    failed = ranked([], status=ExecutionStatus.FAILED, failure_code="timeout")
    for result in score_retrieval(failed, label(needs), k=3):
        assert (result.status, result.reason_code) == (ResultStatus.ERROR, "candidate_failed")


@pytest.mark.parametrize(
    "change",
    [
        {"tenant_id": "tenant_other"},
        {"patient_id": "patient_other"},
        {
            "location": FhirLocation(
                kind="fhir", reference="DocumentReference/doc.A/_history/2", json_pointer="/status"
            )
        },
    ],
)
def test_same_document_in_another_scope_or_version_is_not_relevant(change: dict[str, Any]) -> None:
    item = RetrievedItem(item_id="chunk_1", rank=1, score=0.5, evidence=(source("A", **change),))
    scores = score_retrieval(ranked([], retrieved=(item,)), label({"need_a": [["A"]]}), k=3)
    assert [result.value for result in scores] == [0.0, 0.0, 0.0]


def test_page_and_fhir_locations_of_one_document_are_the_same_source() -> None:
    page = PageLocation(
        kind="page", page=1, box=(0.1, 0.1, 0.2, 0.2), quote="Signed", span_start=0, span_end=6
    )
    cited = evidence(source_id="doc_syn_x", source_version="3", location=page)
    location = FhirLocation(
        kind="fhir", reference="DocumentReference/doc.syn.x/_history/3", json_pointer="/status"
    )
    assert target_of(cited) == target_of(evidence(location=location))


def test_policy_section_is_found_whatever_patient_the_candidate_names() -> None:
    location = PolicyLocation.model_validate_json(
        '{"kind":"policy","policy_id":"fictional-policy-x","revision":"v1","section":"s1",'
        '"effective_from":"2026-01-01T00:00:00Z"}'
    )
    first = target_of(evidence(location=location))
    assert first == target_of(evidence(location=location, patient_id=None))
    other = location.model_copy(update={"revision": "v2"})
    assert first != target_of(evidence(location=other))


def test_k_is_part_of_the_scorer_configuration() -> None:
    at_3 = by_metric(score_retrieval(ranked([["A"]]), label({"n": [["A"]]}), k=3))
    at_5 = by_metric(score_retrieval(ranked([["A"]]), label({"n": [["A"]]}), k=5))
    for metric in (RECALL, NDCG):
        assert at_3[metric].scorer_config_sha256 != at_5[metric].scorer_config_sha256
    assert at_3[RECIPROCAL_RANK] == at_5[RECIPROCAL_RANK]


@pytest.mark.parametrize("change", [{"case_id": "case_other"}, {"split": DatasetSplit.SELECTION}])
def test_label_of_another_case_or_split_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        score_retrieval(ranked([["A"]], **change), label({"n": [["A"]]}), k=3)


def test_invalid_cutoff_and_labels_are_refused() -> None:
    with pytest.raises(ValidationError):
        score_retrieval(ranked([]), label({"n": [["A"]]}), k=0)
    for alternatives in ([], [[]]):
        with pytest.raises(ValidationError):
            label({"n": alternatives})
    need = label({"n": [["A"]]}).needs[0]
    with pytest.raises(ValidationError):
        RelevanceLabel("case_fixture_1", DatasetSplit.TRAIN, (need, need))


LETTERS = st.sampled_from("ABCDXY")


@given(
    ranking=st.lists(st.lists(LETTERS, min_size=1, max_size=3), max_size=8),
    needs=st.lists(
        st.lists(st.lists(LETTERS, min_size=1, max_size=2), min_size=1, max_size=2),
        min_size=1,
        max_size=5,
    ),
    k=st.integers(1, 6),
)
def test_scores_stay_in_range_and_recall_grows_with_k(
    ranking: list[list[str]], needs: list[list[list[str]]], k: int
) -> None:
    labeled = label({f"need_{i}": alternatives for i, alternatives in enumerate(needs)})
    small = by_metric(score_retrieval(ranked(ranking), labeled, k=k))
    large = by_metric(score_retrieval(ranked(ranking), labeled, k=k + 1))
    assert all(r.status is ResultStatus.SUCCESS for r in small.values())
    assert (small[RECALL].value or 0) <= (large[RECALL].value or 0)


def _oracle_case(*expected: ExpectedRequirement) -> OracleCase:
    case = load_cases(ROOT / "data/fixtures/h1", OPEN_SPLITS)[0]
    return OracleCase(
        case_id="case_fixture_1",
        tenant_id="tenant_fixture",
        patient_id="patient_fixture",
        request_id="req_fixture",
        policy_id=case.policy_id,
        policy_revision=case.policy_revision,
        as_of=case.as_of,
        template_family="style_fixture",
        source_group_id="group_fixture",
        split=DatasetSplit.TRAIN,
        expected=expected,
    )


def _gold(letter: str) -> GoldEvidence:
    reference = FhirReference.parse(f"DocumentReference/doc.{letter}/_history/1")
    return GoldEvidence(f"ev_{letter}", reference, "$.content[0].attachment.data")


def test_oracle_evidence_is_alternative_unless_it_is_contradictory() -> None:
    both = (_gold("A"), _gold("B"))
    present = ExpectedRequirement("present", RequirementStatus.PRESENT, both)
    contradictory = ExpectedRequirement("contradictory", RequirementStatus.CONTRADICTORY, both)
    missing = ExpectedRequirement("missing", RequirementStatus.MISSING)
    labeled = label_from_oracle(_oracle_case(present, contradictory, missing))

    assert [need.need_id for need in labeled.needs] == ["present", "contradictory"]
    recall = by_metric(score_retrieval(ranked([["A"]]), labeled, k=3))[RECALL]
    assert (recall.numerator, recall.denominator) == (1, 2)
    assert [f.item_id for f in recall.findings] == ["contradictory"]


def test_every_open_oracle_case_gives_a_label() -> None:
    cases = load_cases(ROOT / "data/fixtures/h1", OPEN_SPLITS)
    labels = {case.case_id: label_from_oracle(case) for case in cases}
    assert labels["case_syn_019"].needs == ()
    two_forms = next(n for n in labels["case_syn_009"].needs if n.need_id == "signed-referral")
    assert len(two_forms.alternatives) == 2
    assert (
        SourceTarget(
            "DocumentReference/doc.syn.009.01/_history/1",
            next(c.tenant_id for c in cases if c.case_id == "case_syn_009"),
            next(c.patient_id for c in cases if c.case_id == "case_syn_009"),
        )
        in two_forms.alternatives[0]
    )
