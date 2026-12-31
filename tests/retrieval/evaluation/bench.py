"""Read the CareEvidenceBench labels as search questions with their relevance labels.

It lives in ``tests``, because no production package may import ``careevidence.evaluation``.
"""

from __future__ import annotations

import hashlib
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from pathlib import Path

from careevidence.domain.bench import (
    BenchCase,
    BenchQuery,
    EvidenceLabel,
    QueryChannel,
    QueryWording,
)
from careevidence.domain.dataset import DatasetSplit, OracleCase
from careevidence.domain.validation import require
from careevidence.evaluation.cases import SplitMembers, load_cases, load_split_manifest
from careevidence.evaluation.scorers.retrieval import (
    EvidenceNeed,
    QuoteTarget,
    RelevanceLabel,
    SourceTarget,
    Target,
)
from careevidence.ingestion.bench.labels import parse_labels


@dataclass(frozen=True, slots=True)
class BenchQuestion:
    """One query, what it must find, and the case and cluster its score belongs to."""

    case: OracleCase
    cluster_id: str
    query: BenchQuery
    label: RelevanceLabel

    @property
    def is_primary(self) -> bool:
        """Say if the primary metric of ADR-031 counts this query."""
        return (
            self.query.answerable
            and self.query.wording is QueryWording.DESCRIPTION
            and self.query.channel is QueryChannel.TEXT
        )


def load_bench(
    directory: Path, splits: Collection[DatasetSplit], *, manifest_sha256: str
) -> tuple[BenchCase, ...]:
    """Read the named splits of one pinned artifact, ordered by case ID.

    The pin is the hash of ``splits.json``, which holds the hash of every label file. The held-out
    split, other cases and files that changed are refused by ``load_cases``. The manifest and the
    labels must also agree on every query and on its kind.
    """
    pinned = (directory / "manifests" / "splits.json").read_bytes()
    require(_sha256(pinned) == manifest_sha256, "The artifact is not the pinned one.")
    load_cases(directory, splits)
    manifest = load_split_manifest(directory)
    found = [
        bench
        for split in dict.fromkeys(splits)
        for bench in _read_split(directory, split, manifest.splits[split])
    ]
    return tuple(sorted(found, key=lambda bench: bench.case.case_id))


def _read_split(
    directory: Path, split: DatasetSplit, members: SplitMembers
) -> tuple[BenchCase, ...]:
    content = (directory / "oracle" / f"{split}.jsonl").read_bytes()
    require(_sha256(content) == members.oracle_sha256, "The labels changed while being read.")
    found = parse_labels(content)
    queries = {
        bench.case.case_id: {query.query_id for query in bench.queries}
        for bench in found
        if bench.queries
    }
    require(
        queries == {case_id: set(ids) for case_id, ids in members.queries.items()},
        "The manifest lists other queries than the labels.",
    )
    # The gates count queries by the manifest, and the primary metric by the labels.
    require(
        {
            (query.query_id, query.wording.value, query.channel.value)
            for bench in found
            for query in bench.queries
        }
        == {
            (query_id, kind.wording.value, kind.channel.value)
            for query_id, kind in members.query_kinds.items()
        },
        "The manifest gives another wording or channel than the labels.",
    )
    return found


def bench_questions(cases: Iterable[BenchCase]) -> tuple[BenchQuestion, ...]:
    """Turn every query into a question. One without an answer keeps an empty label."""
    return tuple(
        BenchQuestion(bench.case, bench.cluster_id, query, _label(bench, query))
        for bench in cases
        for query in bench.queries
    )


def _label(bench: BenchCase, query: BenchQuery) -> RelevanceLabel:
    evidence = {item.gold.evidence_id: item for item in bench.evidence}
    required = {label.requirement_id: label for label in bench.requirements}
    alternatives = tuple(
        frozenset(target for item in group for target in _targets(evidence[item], bench.case))
        for group in required[query.requirement_id].alternatives
    )
    return RelevanceLabel(
        case_id=bench.case.case_id,
        split=bench.case.split,
        needs=(EvidenceNeed(query.requirement_id, alternatives),) if alternatives else (),
        query_id=query.query_id,
    )


def _targets(evidence: EvidenceLabel, case: OracleCase) -> tuple[Target, ...]:
    """Text evidence needs every quote. Structured evidence is the whole source version."""
    source = SourceTarget(str(evidence.gold.reference), case.tenant_id, case.patient_id)
    if not evidence.is_text:
        return (source,)
    return tuple(QuoteTarget(source, quote.ranges) for quote in evidence.quotes)


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()
