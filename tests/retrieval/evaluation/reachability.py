"""Prove that a search can find every quote of a label, before any ranking is judged.

A quote that no visible chunk holds whole would count as a miss of every variant. The scorer of
H6 decides what a chunk holds, so this check and the metrics cannot disagree.
"""

from __future__ import annotations

from collections.abc import Iterable

from careevidence.domain.fhir import FhirScope
from careevidence.evaluation.contracts import CandidateManifest, Origin
from careevidence.evaluation.scorers.retrieval import (
    EvidenceNeed,
    QuoteTarget,
    Relevance,
    RelevanceLabel,
    score_retrieval,
)
from careevidence.retrieval.contracts import MAX_QUERY_CHARS, IndexedChunk, SearchQuery
from careevidence.retrieval.scope import PatientSearchScope, PatientSource
from careevidence.retrieval.service import RetrievalService
from tests.retrieval.builders import ExactRetriever
from tests.retrieval.evaluation.bench import BenchQuestion
from tests.retrieval.evaluation.executions import BlockStarts, RunIdentity, evaluated_run

_RUN = RunIdentity(
    Origin.SIMULATED,
    "reachability",
    CandidateManifest(
        candidate_id="exact",
        code_sha="0" * 40,
        config_sha256="0" * 64,
        index_revision="test_1",
        reranker_revision=None,
    ),
    "reachability",
)


def unreachable_quotes(
    question: BenchQuestion,
    chunks: Iterable[IndexedChunk],
    block_starts: BlockStarts,
    *,
    patient: FhirScope,
) -> tuple[QuoteTarget, ...]:
    """Give the quotes that no chunk visible to the case holds whole, in every alternative.

    A chunk with table rows has no place in the text, so its quotes are unreachable too.
    Structured evidence is read from FHIR and is not checked.
    """
    by_source: dict[str, list[IndexedChunk]] = {}
    for item in chunks:
        if isinstance(item.source, PatientSource):
            by_source.setdefault(str(item.source.pointer.reference), []).append(item)
    quotes = {
        target
        for need in question.label.needs
        for alternative in need.alternatives
        for target in alternative
        if isinstance(target, QuoteTarget)
    }
    scope = PatientSearchScope(patient, question.case.as_of)
    return tuple(
        quote
        for quote in sorted(quotes, key=lambda quote: (quote.source.source, quote.ranges))
        if not any(
            _holds(item, quote, question, scope, block_starts)
            for item in by_source.get(quote.source.source, ())
        )
    )


def _holds(
    item: IndexedChunk,
    quote: QuoteTarget,
    question: BenchQuestion,
    scope: PatientSearchScope,
    block_starts: BlockStarts,
) -> bool:
    """Search for the chunk by its own text, and let the scorer look for the quote in it."""
    engine: ExactRetriever[PatientSearchScope] = ExactRetriever([item])
    text = item.chunk.text[:MAX_QUERY_CHARS]
    service = RetrievalService(engine, engine, config_sha256=_RUN.candidate.config_sha256)
    found = service.retrieve(scope, text, {"chunk": SearchQuery(text)}, patient=scope.patient)
    label = RelevanceLabel(
        case_id=question.label.case_id,
        split=question.label.split,
        needs=(EvidenceNeed("quote", (frozenset({quote}),)),),
        query_id=question.label.query_id,
    )
    run = evaluated_run(found, label, _RUN, patient=scope.patient, block_starts=block_starts)
    recall, *_ = score_retrieval(run.execution, label, k=1, relevance=Relevance.PASSAGE)
    return recall.value == 1
