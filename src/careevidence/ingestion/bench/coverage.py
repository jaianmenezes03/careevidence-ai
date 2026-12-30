"""How many clusters each slice needs, and whether a set of cases has them.

The numbers are the ones of sections 1, 4 and 6 of the case specification.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Set
from dataclasses import dataclass

from careevidence.domain.bench import ABSENT_SLICES, BenchCase, QueryChannel, SliceTag
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.entities import RequirementStatus
from careevidence.ingestion.scenarios import TENANTS

_TRAIN, _SELECTION, _CONFIRMATION = (
    DatasetSplit.TRAIN,
    DatasetSplit.SELECTION,
    DatasetSplit.CONFIRMATION,
)
type _Level = Mapping[DatasetSplit, int]
_A: _Level = {_TRAIN: 6, _SELECTION: 16, _CONFIRMATION: 32}
_B: _Level = {_TRAIN: 6, _SELECTION: 8, _CONFIRMATION: 16}
_C: _Level = {_TRAIN: 3, _SELECTION: 4, _CONFIRMATION: 8}
_LEVEL_A = frozenset(
    {
        SliceTag.DENSE_CHART,
        SliceTag.IDENTIFIER_QUERY,
        SliceTag.PARAPHRASE_QUERY,
        SliceTag.SEMANTIC_DISTRACTOR,
    }
)
_LEVEL_B = frozenset(
    {
        SliceTag.WRONG_ENCOUNTER,
        SliceTag.SAME_NAME_PATIENT,
        SliceTag.CROSS_TENANT_DUPLICATE,
        SliceTag.MISSING_EVIDENCE,
        SliceTag.CONTRADICTORY_EVIDENCE,
        SliceTag.SUPERSEDED_POLICY,
        SliceTag.DOCUMENT_INJECTION,
    }
)
SLICE_MINIMUMS: Mapping[SliceTag, _Level] = {
    tag: _A if tag in _LEVEL_A else _B if tag in _LEVEL_B else _C
    for tag in SliceTag
    if tag not in ABSENT_SLICES
}
CLUSTER_MINIMUMS: _Level = {_TRAIN: 12, _SELECTION: 16, _CONFIRMATION: 32}
CASES_PER_CLUSTER: _Level = {_TRAIN: 9, _SELECTION: 4, _CONFIRMATION: 2}
DENSE_CLUSTERS: _Level = {_TRAIN: 6, _SELECTION: 16, _CONFIRMATION: 32}
DENSE_DISTRACTOR_KINDS = 3
ABSTENTION_CLUSTERS = 16
ABSTENTION_CASES = 24
# Only one fictional policy has a gap, and only one has a revision without a date.
_ONE_POLICY = frozenset({SliceTag.POLICY_GAP, SliceTag.UNDATED_POLICY})


@dataclass(frozen=True, slots=True)
class SliceCount:
    cases: int
    clusters: int
    queries: int


def slice_counts(cases: Iterable[BenchCase]) -> dict[SliceTag, SliceCount]:
    """Count the cases, clusters and queries of every slice, also of the ones with none."""
    held: dict[str, list[BenchCase]] = defaultdict(list)
    for bench in cases:
        for tag in bench.case.slice_tags:
            held[tag].append(bench)
    return {
        tag: SliceCount(
            cases=len(held[tag]),
            clusters=len({bench.cluster_id for bench in held[tag]}),
            queries=sum(len(bench.queries) for bench in held[tag]),
        )
        for tag in SliceTag
    }


def coverage_gaps(split: DatasetSplit, cases: tuple[BenchCase, ...]) -> tuple[str, ...]:
    """Say everything that one split still lacks. An empty result means that it is complete."""
    clusters: dict[str, list[BenchCase]] = defaultdict(list)
    for bench in cases:
        clusters[bench.cluster_id].append(bench)
    gaps = _missing("clusters", len(clusters), CLUSTER_MINIMUMS[split])
    for cluster_id, members in sorted(clusters.items()):
        gaps += _missing(f"{cluster_id}: cases", len(members), CASES_PER_CLUSTER[split])
        if {bench.case.tenant_id for bench in members} != set(TENANTS):
            gaps.append(f"{cluster_id}: one tenant has no case")
    gaps += _slice_gaps(split, cases)
    gaps += _dense_gaps(split, clusters)
    statuses = {e.status for bench in cases for e in bench.case.expected}
    gaps += [
        f"no {status.value} requirement" for status in RequirementStatus if status not in statuses
    ]
    if not any(_is_complete(bench) and bench.distractors for bench in cases):
        gaps.append("no fully present case with a distractor")
    if split is _CONFIRMATION:
        abstaining = [bench for bench in cases if bench.case.must_abstain]
        found = len({bench.cluster_id for bench in abstaining})
        gaps += _missing("clusters with an abstention", found, ABSTENTION_CLUSTERS)
        if len(abstaining) > ABSTENTION_CASES:
            gaps.append(f"abstentions: {len(abstaining)} cases, at most {ABSTENTION_CASES}")
    return tuple(gaps)


def _missing(name: str, found: int, minimum: int) -> list[str]:
    return [f"{name}: {found} of {minimum}"] if found < minimum else []


def _is_complete(bench: BenchCase) -> bool:
    expected = bench.case.expected
    return bool(expected) and all(e.status is RequirementStatus.PRESENT for e in expected)


def _slice_gaps(split: DatasetSplit, cases: tuple[BenchCase, ...]) -> list[str]:
    gaps = []
    counts = slice_counts(cases)
    for tag, minimums in SLICE_MINIMUMS.items():
        gaps += _missing(tag.value, counts[tag].clusters, minimums[split])
        held = [bench for bench in cases if tag.value in bench.case.slice_tags]
        if held and _values(held, lambda b: b.case.tenant_id) < set(TENANTS):
            gaps.append(f"{tag.value}: only one tenant")
        if held and tag not in _ONE_POLICY and len(_values(held, lambda b: b.case.policy_id)) < 2:
            gaps.append(f"{tag.value}: only one policy")
    return gaps


def _values(cases: Iterable[BenchCase], key: Callable[[BenchCase], str]) -> Set[str]:
    return {key(bench) for bench in cases}


def _dense_gaps(split: DatasetSplit, clusters: Mapping[str, list[BenchCase]]) -> list[str]:
    """A dense chart needs a text query with an answer, and several kinds of distractor."""
    gaps, useful = [], set()
    for cluster_id, members in clusters.items():
        dense = [b for b in members if SliceTag.DENSE_CHART.value in b.case.slice_tags]
        for patient in sorted({bench.case.patient_id for bench in dense}):
            charts = [bench for bench in dense if bench.case.patient_id == patient]
            kinds = {item.kind for bench in charts for item in bench.distractors}
            gaps += _missing(f"{patient}: distractor kinds", len(kinds), DENSE_DISTRACTOR_KINDS)
            if any(
                q.answerable and q.channel is QueryChannel.TEXT for b in charts for q in b.queries
            ):
                useful.add(cluster_id)
    return gaps + _missing("clusters with a dense chart", len(useful), DENSE_CLUSTERS[split])
