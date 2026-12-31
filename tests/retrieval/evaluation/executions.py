"""Hand the result of the retrieval path to the H6 scorers. No metric is computed here.

It lives in ``tests``, because no production package may import ``careevidence.evaluation``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from careevidence.domain.bench import CellRange
from careevidence.domain.documents import RowSpan, TextSpan
from careevidence.domain.evidence import EvidenceRef, FhirLocator, PageLocator, PolicyLocator
from careevidence.domain.fhir import FhirReference, FhirScope
from careevidence.domain.validation import require
from careevidence.evaluation.contracts import (
    CandidateExecution,
    CandidateManifest,
    Evidence,
    ExecutionStatus,
    FhirLocation,
    Origin,
    PageLocation,
    Passage,
    PolicyLocation,
    RetrievedItem,
    Task,
)
from careevidence.evaluation.scorers.retrieval import RelevanceLabel
from careevidence.retrieval.context import evidence_for
from careevidence.retrieval.contracts import IndexedChunk
from careevidence.retrieval.rerank import DegradationReason, RerankedCandidate
from careevidence.retrieval.scope import PatientSource
from careevidence.retrieval.service import RetrievalResult

# Where a block is in the decoded source text: the start of its text, or the range of every cell.
type BlockPlace = int | tuple[CellRange, ...]
type BlockPlaces = Mapping[FhirReference, Mapping[str, BlockPlace]]


@dataclass(frozen=True, slots=True)
class RunIdentity:
    """What tells one run of one candidate from every other run."""

    origin: Origin
    dataset_version: str
    candidate: CandidateManifest
    execution_id: str
    seed: int = 0
    repetition: int = 1


@dataclass(frozen=True, slots=True)
class EvaluatedRun:
    """An execution for the scorers. A degraded one did not use the order of its reranker."""

    execution: CandidateExecution
    degraded: DegradationReason | None


def evaluated_run(
    result: RetrievalResult,
    label: RelevanceLabel,
    run: RunIdentity,
    *,
    patient: FhirScope,
    block_places: BlockPlaces,
    latency_ms: float | None = None,
) -> EvaluatedRun:
    """Describe the whole ranking, before the context budget, as the answer to one label."""
    require(
        label.query_id is None or len(result.outcomes) == 1,
        "The ranking mixes several queries, so it cannot answer one of them.",
    )
    require(
        (run.candidate.index_revision, run.candidate.reranker_revision)
        == (result.index_version, result.reranker_id),
        "The candidate names another index or reranker than the one that ran.",
    )
    require(
        run.candidate.config_sha256 == result.config_sha256,
        "The candidate names another retrieval configuration than the one that ran.",
    )
    execution = CandidateExecution(
        schema_version=1,
        origin=run.origin,
        dataset_version=run.dataset_version,
        split=label.split,
        case_id=label.case_id,
        query_id=label.query_id,
        candidate=run.candidate,
        seed=run.seed,
        repetition=run.repetition,
        execution_id=run.execution_id,
        task=Task.RETRIEVAL,
        status=ExecutionStatus.COMPLETED,
        retrieved=tuple(_item(found, patient, block_places) for found in result.ranking),
        latency_ms=latency_ms,
    )
    degradation = result.degradation
    return EvaluatedRun(execution, None if degradation is None else degradation.reason)


def _item(found: RerankedCandidate, patient: FhirScope, block_places: BlockPlaces) -> RetrievedItem:
    item = found.pooled.item
    evidence = _evidence(evidence_for(item.source, patient))
    fused = max(finding.candidate.fused_score for finding in found.pooled.found_by)
    return RetrievedItem(
        item_id=item.chunk.chunk_id,
        rank=found.rank,
        score=fused if found.score is None else found.score,
        evidence=(evidence,),
        passages=tuple(
            Passage(evidence_id=evidence.evidence_id, start=start, end=end)
            for start, end in source_ranges(item, block_places)
        ),
    )


def source_ranges(item: IndexedChunk, block_places: BlockPlaces) -> tuple[tuple[int, int], ...]:
    """Move the spans of a chunk from its blocks to the whole source text.

    It gives nothing when one part has no known place. The scorer then reports an error. With
    only the known parts, a quote in the other part would count as missed.
    """
    if not isinstance(item.source, PatientSource):
        return ()
    places = block_places.get(item.source.pointer.reference, {})
    ranges: list[tuple[int, int]] = []
    for span in item.chunk.sources:
        found = _span_ranges(span, places.get(span.block_id))
        if not found:
            return ()
        ranges += found
    return tuple(ranges)


def _span_ranges(span: TextSpan | RowSpan, place: BlockPlace | None) -> list[tuple[int, int]]:
    """Give one range for text, and one for each cell of the rows."""
    if isinstance(span, TextSpan):
        return [(place + span.start, place + span.end)] if isinstance(place, int) else []
    if not isinstance(place, tuple):
        return []
    rows = range(span.first_row, span.last_row + 1)
    cells = [cell for cell in place if cell.row in rows]
    return [(cell.start, cell.end) for cell in cells] if {c.row for c in cells} == set(rows) else []


def _evidence(reference: EvidenceRef) -> Evidence:
    return Evidence(
        evidence_id=reference.evidence_id,
        tenant_id=reference.tenant_id,
        patient_id=reference.patient_id,
        source_id=reference.source_id,
        source_version=reference.source_version,
        source_sha256=reference.source_sha256,
        location=_location(reference.locator),
    )


def _location(
    locator: PageLocator | FhirLocator | PolicyLocator,
) -> PageLocation | FhirLocation | PolicyLocation:
    if isinstance(locator, FhirLocator):
        return FhirLocation(
            kind="fhir", reference=str(locator.reference), json_pointer=locator.json_pointer
        )
    if isinstance(locator, PolicyLocator):
        return PolicyLocation(
            kind="policy",
            policy_id=locator.policy_id,
            revision=locator.revision,
            section=locator.section,
            effective_from=locator.effective_from,
        )
    # Retrieval gives no page citation until parsed documents are indexed (G1).
    raise NotImplementedError
