"""The bridge from retrieval results to the H6 scorers, over the H1 corpus.

The H1 charts are too small to compare variants, so nothing here is a reported result.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from careevidence.domain.bench import CellRange
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.documents import RowSpan, TextSpan
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import FhirScope
from careevidence.evaluation.cases import OPEN_SPLITS, load_cases
from careevidence.evaluation.contracts import CandidateManifest, Origin, ResultStatus
from careevidence.evaluation.scorers.retrieval import (
    EvidenceNeed,
    QuoteTarget,
    Relevance,
    RelevanceLabel,
    SourceTarget,
    label_from_oracle,
    score_retrieval,
)
from careevidence.ingestion.corpus import load_corpus
from careevidence.retrieval.contracts import IndexedChunk, SearchQuery
from careevidence.retrieval.ports import RerankerPort, RerankerTimeoutError
from careevidence.retrieval.rerank import DegradationReason
from careevidence.retrieval.scope import (
    PatientSearchScope,
    PatientSource,
    PolicySearchScope,
    PolicySource,
)
from careevidence.retrieval.service import RetrievalResult, RetrievalService
from tests.contract.fhir_contract import FIXTURE_DIR, scope_for
from tests.retrieval.builders import (
    ExactRetriever,
    fixture_chunks,
    fixture_texts,
    indexed,
    pointer,
    sha,
    text_blocks,
)
from tests.retrieval.evaluation.executions import RunIdentity, evaluated_run, source_ranges

CORPUS = load_corpus(FIXTURE_DIR / "fhir")
TEXTS = fixture_texts(CORPUS)
STARTS = {
    reference: {name: start for name, start, _ in text_blocks(text)}
    for reference, text in TEXTS.items()
}
NOW = datetime(2026, 6, 1, tzinfo=UTC)
PATIENT = FhirScope("actor", "tenant_a", "patient_1")
SOURCE = PatientSource("tenant_a", "patient_1", pointer("doc.1", 1, NOW, NOW), "letter")
KNOWN = {SOURCE.pointer.reference: {"block_1": 100}}
CONFIG = sha("config")
LABEL = RelevanceLabel("case_1", DatasetSplit.TRAIN, (), "query_1")


class FakeReranker:
    model_id = "fake@1"
    timeout_seconds = 1.0

    def __init__(self, *scores: float) -> None:
        self._scores = scores

    def score(self, query: str, passages: Sequence[str]) -> tuple[float, ...]:
        if not self._scores:
            raise RerankerTimeoutError
        return self._scores


def identity(
    reranker: str | None = None, index: str = "test_1", config: str = CONFIG
) -> RunIdentity:
    candidate = CandidateManifest(
        candidate_id="exact",
        code_sha="0" * 40,
        config_sha256=config,
        index_revision=index,
        reranker_revision=reranker,
    )
    return RunIdentity(Origin.SIMULATED, "h1", candidate, "execution_1")


def search(
    items: Sequence[IndexedChunk],
    *queries: str,
    patient: FhirScope = PATIENT,
    as_of: datetime = NOW,
    reranker: RerankerPort | None = None,
    config_sha256: str | None = CONFIG,
) -> RetrievalResult:
    engine: ExactRetriever[PatientSearchScope] = ExactRetriever(items)
    service = RetrievalService(engine, engine, reranker=reranker, config_sha256=config_sha256)
    named = {f"q{number}": SearchQuery(text) for number, text in enumerate(queries)}
    return service.retrieve(PatientSearchScope(patient, as_of), queries[0], named, patient=patient)


def test_every_fixture_chunk_is_found_at_its_place_in_the_source_text() -> None:
    later_blocks = 0
    for item in fixture_chunks(CORPUS):
        assert isinstance(item.source, PatientSource)
        text = TEXTS[item.source.pointer.reference]
        ranges = source_ranges(item, STARTS)
        assert "\n\n".join(text[start:end] for start, end in ranges) == item.chunk.text
        later_blocks += len(ranges) > 1
    assert later_blocks > 0


def test_text_blocks_keep_their_place_after_extra_blank_lines() -> None:
    text = "\n\nfirst\n\n\n\nsecond\n\n\nthird"
    blocks = text_blocks(text)
    assert [name for name, _, _ in blocks] == ["block_0", "block_1", "block_2"]
    assert [text[start : start + len(part)] for _, start, part in blocks] == [
        part for _, _, part in blocks
    ]


def test_the_scorers_find_every_gold_document_of_the_open_cases() -> None:
    """Every line of the gold document is a quote, so a wrong position would be a miss."""
    items = fixture_chunks(CORPUS)
    texts = {str(reference): text for reference, text in TEXTS.items()}
    checked = 0
    for case in load_cases(FIXTURE_DIR, OPEN_SPLITS):
        patient = scope_for(case.patient_id, case.tenant_id)
        for need in label_from_oracle(case).needs:
            for alternative in need.alternatives:
                for target in alternative:
                    assert isinstance(target, SourceTarget)
                    if target.source not in texts:
                        continue  # structured evidence is read from FHIR, not searched
                    text = texts[target.source]
                    quotes = frozenset(
                        QuoteTarget(target, ((text.index(line), text.index(line) + len(line)),))
                        for line in text.splitlines()
                        if line.strip()
                    )
                    label = RelevanceLabel(
                        case.case_id, case.split, (EvidenceNeed("need", (quotes,)),), "query_1"
                    )
                    found = search(items, text[:1000], patient=patient, as_of=case.as_of)
                    run = evaluated_run(
                        found, label, identity(), patient=patient, block_places=STARTS
                    )
                    for relevance in Relevance:
                        recall, *_ = score_retrieval(
                            run.execution, label, k=50, relevance=relevance
                        )
                        assert (recall.status, recall.value) == (ResultStatus.SUCCESS, 1)
                    checked += 1
    assert checked > 0


def test_a_chunk_with_a_part_that_has_no_place_reports_no_passage() -> None:
    item = indexed("a", SOURCE)
    text = TextSpan("block_1", 5, 9)
    placed = replace(item, chunk=replace(item.chunk, sources=(text,)))
    table = replace(item, chunk=replace(item.chunk, sources=(text, RowSpan("block_1", 0, 1))))
    unknown = replace(item, chunk=replace(item.chunk, sources=(text, TextSpan("block_2", 0, 1))))
    assert source_ranges(placed, KNOWN) == ((105, 109),)
    assert source_ranges(table, KNOWN) == ()
    assert source_ranges(unknown, KNOWN) == ()
    assert source_ranges(placed, {}) == ()

    quote = QuoteTarget(
        SourceTarget("DocumentReference/doc.1/_history/1", "tenant_a", "patient_1"), ((105, 109),)
    )
    label = replace(LABEL, needs=(EvidenceNeed("need", (frozenset({quote}),)),))
    for chunk, status in ((placed, ResultStatus.SUCCESS), (table, ResultStatus.ERROR)):
        run = evaluated_run(
            search([chunk], "signed"), label, identity(), patient=PATIENT, block_places=KNOWN
        )
        results = score_retrieval(run.execution, label, k=5, relevance=Relevance.PASSAGE)
        assert {result.status for result in results} == {status}


def test_table_rows_report_the_cells_of_those_rows_and_no_others() -> None:
    cells = tuple(
        CellRange(row, column, "ab", start, start + 2)
        for row, column, start in ((0, 0, 10), (0, 1, 13), (1, 0, 20), (1, 1, 23), (3, 0, 30))
    )
    known = {SOURCE.pointer.reference: {"block_1": 100, "table_1": cells}}

    def ranges(*spans: TextSpan | RowSpan) -> tuple[tuple[int, int], ...]:
        item = indexed("a", SOURCE)
        return source_ranges(replace(item, chunk=replace(item.chunk, sources=spans)), known)

    assert ranges(RowSpan("table_1", 1, 1)) == ((20, 22), (23, 25))
    assert ranges(TextSpan("block_1", 5, 9), RowSpan("table_1", 0, 0)) == (
        (105, 109),
        (10, 12),
        (13, 15),
    )
    assert ranges(RowSpan("table_1", 0, 1)) == ((10, 12), (13, 15), (20, 22), (23, 25))
    # Row 2 has no known cell, and a kind of span never uses the place of the other kind.
    assert ranges(RowSpan("table_1", 1, 3)) == ()
    assert ranges(TextSpan("table_1", 0, 1)) == ()


def test_a_reranked_run_keeps_the_order_and_the_scores_of_the_model() -> None:
    items = [indexed("a", SOURCE), indexed("b", SOURCE)]
    result = search(items, "signed", reranker=FakeReranker(0.1, 0.9))
    run = evaluated_run(
        result, LABEL, identity("fake@1"), patient=PATIENT, block_places=KNOWN, latency_ms=12.5
    )
    found = [(i.item_id, i.rank, i.score) for i in run.execution.retrieved]
    assert found == [("b", 1, 0.9), ("a", 2, 0.1)]
    assert run.degraded is None
    assert run.execution.latency_ms == 12.5
    assert (run.execution.case_id, run.execution.query_id) == ("case_1", "query_1")


def test_a_degraded_run_is_marked_and_keeps_the_fused_order_and_scores() -> None:
    items = [indexed("a", SOURCE), indexed("b", SOURCE)]
    failed = evaluated_run(
        search(items, "signed", reranker=FakeReranker()),
        LABEL,
        identity("fake@1"),
        patient=PATIENT,
        block_places=KNOWN,
    )
    plain = evaluated_run(
        search(items, "signed"), LABEL, identity(), patient=PATIENT, block_places=KNOWN
    )
    assert (failed.degraded, plain.degraded) == (DegradationReason.TIMEOUT, None)
    assert failed.execution.retrieved == plain.execution.retrieved
    assert all(item.score > 0 for item in plain.execution.retrieved)


def test_the_ranking_of_several_queries_cannot_answer_one_of_them() -> None:
    result = search([indexed("a", SOURCE)], "signed", "form")
    with pytest.raises(ValidationError, match="several queries"):
        evaluated_run(result, LABEL, identity(), patient=PATIENT, block_places=KNOWN)
    whole_case = replace(LABEL, query_id=None)
    run = evaluated_run(result, whole_case, identity(), patient=PATIENT, block_places=KNOWN)
    assert run.execution.query_id is None


@pytest.mark.parametrize(
    "wrong", [identity("other@1"), identity("fake@1", index="other"), identity()]
)
def test_a_manifest_of_another_index_or_model_is_refused(wrong: RunIdentity) -> None:
    result = search([indexed("a", SOURCE)], "signed", reranker=FakeReranker(0.5))
    with pytest.raises(ValidationError, match="another index or reranker"):
        evaluated_run(result, LABEL, wrong, patient=PATIENT, block_places=KNOWN)


@pytest.mark.parametrize("ran", [sha("other"), None])
def test_a_result_of_another_configuration_or_of_none_is_refused(ran: str | None) -> None:
    result = search([indexed("a", SOURCE)], "signed", config_sha256=ran)
    with pytest.raises(ValidationError, match="another retrieval configuration"):
        evaluated_run(result, LABEL, identity(), patient=PATIENT, block_starts=KNOWN)


def test_a_policy_is_scored_by_its_section_and_needs_no_passage() -> None:
    source = PolicySource("policy_1", "r1", "imaging", sha("policy"), NOW)
    engine: ExactRetriever[PolicySearchScope] = ExactRetriever([indexed("p", source)])
    result = RetrievalService(engine, engine, config_sha256=CONFIG).retrieve(
        PolicySearchScope("policy_1", "r1", NOW),
        "signed",
        {"only": SearchQuery("signed")},
        patient=PATIENT,
    )
    need = EvidenceNeed("need", (frozenset({SourceTarget("Policy/policy_1/r1/imaging")}),))
    label = replace(LABEL, needs=(need,))
    run = evaluated_run(result, label, identity(), patient=PATIENT, block_places={})
    recall, *_ = score_retrieval(run.execution, label, k=1, relevance=Relevance.PASSAGE)
    assert recall.value == 1
