"""Passage relevance against ranges counted by hand."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.contracts import (
    CandidateExecution,
    Evidence,
    FhirLocation,
    MetricResult,
    Passage,
    ResultStatus,
    RetrievedItem,
    Task,
)
from careevidence.evaluation.identity import output_sha256
from careevidence.evaluation.scorers.retrieval import (
    EvidenceNeed,
    QuoteTarget,
    Relevance,
    RelevanceLabel,
    SourceTarget,
    score_retrieval,
    target_of,
)
from tests.evaluation.builders import evidence, execution

ROOT = Path(__file__).parents[2]
CASES = json.loads((ROOT / "evals/fixtures/retrieval_passages.json").read_bytes())["cases"]
K = 3


def source(name: str) -> Evidence:
    location = FhirLocation(
        kind="fhir",
        reference=f"DocumentReference/doc.{name}/_history/1",
        json_pointer="/content/0/attachment/data",
    )
    return evidence(evidence_id=f"ev_{name}", location=location)


def ranked(ranking: list[list[Any]]) -> CandidateExecution:
    items = tuple(
        RetrievedItem(
            item_id=f"chunk_{rank}",
            rank=rank,
            score=0.5,
            evidence=(source(name),),
            passages=tuple(
                Passage(evidence_id=f"ev_{name}", start=start, end=end) for start, end in ranges
            ),
        )
        for rank, (name, ranges) in enumerate(ranking, start=1)
    )
    return execution(task=Task.RETRIEVAL, output=None, draft=None, retrieved=items)


def quote(name: str, *ranges: tuple[int, int]) -> QuoteTarget:
    return QuoteTarget(target_of(source(name)), ranges)


def label(*alternatives: frozenset[SourceTarget | QuoteTarget]) -> RelevanceLabel:
    return RelevanceLabel(
        "case_fixture_1", DatasetSplit.TRAIN, (EvidenceNeed("need", alternatives),)
    )


def met_at(results: tuple[MetricResult, ...]) -> tuple[float | None, float | None]:
    """Give recall and nDCG, which for one need is 1 / log2(rank + 1)."""
    recall, _, ndcg = results
    return recall.value, ndcg.value


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_the_need_is_met_at_the_rank_counted_by_hand(case: dict[str, Any]) -> None:
    need = label(
        *(
            frozenset(quote(name, *(tuple(r) for r in ranges)) for name, ranges in alternative)
            for alternative in case["need"]
        )
    )
    discount = {None: 0.0, 1: 1.0, 2: 0.63093, 3: 0.5}
    for relevance, rank in (
        (Relevance.PASSAGE, case["met_at"]),
        (Relevance.SOURCE_VERSION, case["source_met_at"]),
    ):
        found = met_at(score_retrieval(ranked(case["ranking"]), need, k=K, relevance=relevance))
        assert found == (float(rank is not None), pytest.approx(discount[rank], abs=1e-5))


def test_the_relevance_is_part_of_the_configuration_and_the_old_one_is_the_default() -> None:
    run, need = ranked([["A", [[0, 30]]]]), label(frozenset({quote("A", (10, 20))}))
    default = score_retrieval(run, need, k=K)
    assert default == score_retrieval(run, need, k=K, relevance=Relevance.SOURCE_VERSION)
    for old, new in zip(
        default, score_retrieval(run, need, k=K, relevance=Relevance.PASSAGE), strict=True
    ):
        assert old.scorer_config_sha256 != new.scorer_config_sha256


def test_reciprocal_rank_counts_the_first_passage_with_any_quote() -> None:
    need = label(frozenset({quote("A", (10, 20)), quote("A", (50, 60))}))
    run = ranked([["A", [[30, 40]]], ["A", [[45, 70]]]])
    assert score_retrieval(run, need, k=K, relevance=Relevance.PASSAGE)[1].value == 0.5


def test_a_document_without_positions_is_an_error_and_not_a_zero() -> None:
    need = label(frozenset({quote("A", (10, 20))}))
    run = ranked([["A", [[0, 30]]], ["B", []]])
    for result in score_retrieval(run, need, k=K, relevance=Relevance.PASSAGE):
        assert (result.status, result.reason_code) == (
            ResultStatus.ERROR,
            "passages_not_reported",
        )
    assert score_retrieval(run, need, k=K)[0].value == 1


def test_structured_evidence_has_no_quote_and_matches_by_version() -> None:
    location = FhirLocation(
        kind="fhir", reference="Coverage/cov.1/_history/1", json_pointer="/period"
    )
    coverage = evidence(location=location)
    item = RetrievedItem(item_id="c", rank=1, score=0.5, evidence=(coverage,))
    run = execution(task=Task.RETRIEVAL, output=None, draft=None, retrieved=(item,))
    need = label(frozenset({target_of(coverage)}))
    assert score_retrieval(run, need, k=K, relevance=Relevance.PASSAGE)[0].value == 1


def test_a_document_label_without_quotes_is_refused() -> None:
    need = label(frozenset({target_of(source("A"))}))
    with pytest.raises(ValidationError, match="quotes"):
        score_retrieval(ranked([]), need, k=K, relevance=Relevance.PASSAGE)


@pytest.mark.parametrize("ranges", [(), ((5, 5),), ((-1, 5),), ((9, 5),)])
def test_an_impossible_quote_is_refused(ranges: tuple[tuple[int, int], ...]) -> None:
    with pytest.raises(ValidationError):
        quote("A", *ranges)


@pytest.mark.parametrize(
    "change", [{"start": 5, "end": 5}, {"start": -1}, {"evidence_id": "ev_other"}]
)
def test_an_impossible_passage_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="validation error"):
        RetrievedItem(
            item_id="chunk_1",
            rank=1,
            score=0.5,
            evidence=(source("A"),),
            passages=(Passage(**({"evidence_id": "ev_A", "start": 0, "end": 9} | change)),),
        )


def test_the_positions_are_part_of_the_output() -> None:
    assert output_sha256(ranked([["A", [[0, 30]]]])) != output_sha256(ranked([["A", [[0, 31]]]]))
