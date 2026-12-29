"""Recall@K, reciprocal rank and nDCG@K over the evidence a query needs.

The counting rules for alternatives, duplicates and ties are in ADR-036.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from math import log2

from careevidence.domain.dataset import DatasetSplit, ExpectedRequirement, OracleCase
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.validation import require
from careevidence.evaluation.contracts import (
    CandidateExecution,
    Evidence,
    ExecutionStatus,
    FhirLocation,
    Finding,
    MetricResult,
    PolicyLocation,
    ResultStatus,
    RetrievedItem,
)
from careevidence.evaluation.scorers.outcomes import CANDIDATE_FAILED, NoScore, Score, Scorer

_DOCUMENT = "DocumentReference/"
_NO_ANSWER = NoScore(ResultStatus.NOT_APPLICABLE, "no_relevant_evidence")
# Without positions nobody knows what was found, so this is never a bad ranking.
_NO_PASSAGES = NoScore(ResultStatus.ERROR, "passages_not_reported")


class Relevance(StrEnum):
    """What makes a retrieved item right."""

    SOURCE_VERSION = "source_version"  # any part of the right version
    PASSAGE = "passage"  # the text that holds the whole quote


@dataclass(frozen=True, slots=True)
class SourceTarget:
    """One source version in its scope. A policy is public, so it has no scope."""

    source: str
    tenant_id: str | None = None
    patient_id: str | None = None


@dataclass(frozen=True, slots=True)
class QuoteTarget:
    """One quote of a source. When the source repeats it, any of its ranges is enough.

    A range is ``[start, end)`` in characters of the decoded source text.
    """

    source: SourceTarget
    ranges: tuple[tuple[int, int], ...]

    def __post_init__(self) -> None:
        require(
            bool(self.ranges) and all(0 <= start < end for start, end in self.ranges),
            "A quote needs at least one range that is not empty.",
        )


type Target = SourceTarget | QuoteTarget


@dataclass(frozen=True, slots=True)
class EvidenceNeed:
    """Something the query must find.

    Any one alternative is enough, and an alternative needs all of its sources and quotes.
    """

    need_id: str
    alternatives: tuple[frozenset[Target], ...]

    def __post_init__(self) -> None:
        require(
            bool(self.alternatives) and all(self.alternatives),
            "A need must have at least one source in each alternative.",
        )


@dataclass(frozen=True, slots=True)
class RelevanceLabel:
    """What one query must find. No need means that the query has no answer."""

    case_id: str
    split: DatasetSplit
    needs: tuple[EvidenceNeed, ...]
    query_id: str | None = None

    def __post_init__(self) -> None:
        ids = {need.need_id for need in self.needs}
        require(len(ids) == len(self.needs), "Need IDs must be unique.")


def target_of(evidence: Evidence) -> SourceTarget:
    """Name the source version the evidence comes from, whatever its position inside it."""
    location = evidence.location
    if isinstance(location, PolicyLocation):
        parts = (location.policy_id, location.revision, location.section)
        return SourceTarget("/".join(("Policy", *parts)))
    if isinstance(location, FhirLocation):
        source = location.reference
    else:
        # Plain text on purpose: a candidate can report an ID that is not valid in the domain.
        fhir_id = evidence.source_id.replace("_", ".")
        source = f"DocumentReference/{fhir_id}/_history/{evidence.source_version}"
    return SourceTarget(source, evidence.tenant_id, evidence.patient_id)


def label_from_oracle(case: OracleCase) -> RelevanceLabel:
    """Make one need of each requirement that has gold evidence."""
    return RelevanceLabel(
        case_id=case.case_id,
        split=case.split,
        needs=tuple(
            EvidenceNeed(expected.requirement_id, _alternatives(case, expected))
            for expected in case.expected
            if expected.gold_evidence
        ),
    )


def _alternatives(case: OracleCase, expected: ExpectedRequirement) -> tuple[frozenset[Target], ...]:
    targets = [
        SourceTarget(str(gold.reference), case.tenant_id, case.patient_id)
        for gold in expected.gold_evidence
    ]
    if expected.status is RequirementStatus.CONTRADICTORY:
        return (frozenset(targets),)
    return tuple(frozenset({target}) for target in targets)


def score_retrieval(
    execution: CandidateExecution,
    label: RelevanceLabel,
    *,
    k: int,
    relevance: Relevance = Relevance.SOURCE_VERSION,
) -> tuple[MetricResult, ...]:
    """Score one ranked list. The reciprocal rank reads the whole list and ignores K."""
    require(k >= 1, "K must be at least 1.")
    require(
        (execution.case_id, execution.query_id, execution.split)
        == (label.case_id, label.query_id, label.split),
        "The label belongs to another case, query or split.",
    )
    targets = {
        target
        for need in label.needs
        for alternative in need.alternatives
        for target in alternative
    }
    if relevance is Relevance.PASSAGE:
        require(
            not any(
                isinstance(t, SourceTarget) and t.source.startswith(_DOCUMENT) for t in targets
            ),
            "Passage relevance needs the quotes of every document in the label.",
        )
    at_k: dict[str, str | int] = {"relevance": relevance.value, "k": k}
    recall = Scorer("retrieval.recall_at_k", at_k)
    reciprocal_rank = Scorer("retrieval.reciprocal_rank", {"relevance": relevance.value})
    ndcg = Scorer("retrieval.ndcg_at_k", at_k)
    if outcome := _no_score(execution, label, relevance):
        return tuple(s.score_case(execution, outcome) for s in (recall, reciprocal_rank, ndcg))

    first_ranks = _first_ranks(execution, targets, relevance)
    met_at = {need.need_id: _rank_when_met(need, first_ranks) for need in label.needs}
    return (
        recall.score_case(execution, _recall(met_at, k)),
        reciprocal_rank.score_case(execution, _reciprocal_rank(first_ranks)),
        ndcg.score_case(execution, _ndcg(met_at.values(), k)),
    )


def _no_score(
    execution: CandidateExecution, label: RelevanceLabel, relevance: Relevance
) -> NoScore | None:
    if execution.status is ExecutionStatus.FAILED:
        return CANDIDATE_FAILED
    if not label.needs:
        return _NO_ANSWER
    if relevance is Relevance.PASSAGE and not all(map(_reports_passages, execution.retrieved)):
        return _NO_PASSAGES
    return None


def _reports_passages(item: RetrievedItem) -> bool:
    located = {passage.evidence_id for passage in item.passages}
    return all(
        evidence.evidence_id in located
        for evidence in item.evidence
        if target_of(evidence).source.startswith(_DOCUMENT)
    )


def _first_ranks(
    execution: CandidateExecution, targets: Iterable[Target], relevance: Relevance
) -> dict[Target, int]:
    """Give the first rank of each target that was found."""
    ranks: dict[Target, int] = {}
    for target in targets:
        for item in execution.retrieved:
            if _holds(item, target, relevance):
                ranks[target] = item.rank
                break
    return ranks


def _holds(item: RetrievedItem, target: Target, relevance: Relevance) -> bool:
    source = target.source if isinstance(target, QuoteTarget) else target
    ids = {e.evidence_id for e in item.evidence if target_of(e) == source}
    if isinstance(target, SourceTarget) or relevance is Relevance.SOURCE_VERSION:
        return bool(ids)
    spans = _joined((p.start, p.end) for p in item.passages if p.evidence_id in ids)
    return any(
        first <= start and end <= last for start, end in target.ranges for first, last in spans
    )


def _joined(spans: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    """Join parts that touch or overlap, because an item can be cut from several."""
    joined: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if joined and start <= joined[-1][1]:
            joined[-1] = (joined[-1][0], max(joined[-1][1], end))
        else:
            joined.append((start, end))
    return joined


def _rank_when_met(need: EvidenceNeed, first_ranks: Mapping[Target, int]) -> int | None:
    """Give the rank that completes the first alternative, or None if none is complete."""
    return min(
        (
            max(first_ranks[target] for target in alternative)
            for alternative in need.alternatives
            if alternative <= first_ranks.keys()
        ),
        default=None,
    )


def _recall(met_at: Mapping[str, int | None], k: int) -> Score:
    findings = [
        Finding(reason_code="not_retrieved" if rank is None else "ranked_after_k", item_id=need_id)
        for need_id, rank in met_at.items()
        if rank is None or rank > k
    ]
    return Score.ratio(len(met_at) - len(findings), len(met_at), findings)


def _reciprocal_rank(first_ranks: Mapping[Target, int]) -> Score:
    return Score.ratio(1, min(first_ranks.values())) if first_ranks else Score(0.0)


def _ndcg(met_at: Iterable[int | None], k: int) -> Score:
    """Give each need its own place, so an item that meets several cannot pass the ideal."""
    needs = list(met_at)
    gain, place = 0.0, 0
    for rank in sorted(rank for rank in needs if rank is not None):
        place = max(rank, place + 1)
        if place <= k:
            gain += _discount(place)
    ideal = sum(_discount(place) for place in range(1, min(len(needs), k) + 1))
    return Score.ratio(gain, ideal)


def _discount(place: int) -> float:
    return 1 / log2(place + 1)
