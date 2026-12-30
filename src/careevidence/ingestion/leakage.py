"""Audit a labeled corpus for leakage between splits and from labels into content."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Callable, Mapping, Set
from dataclasses import dataclass
from enum import StrEnum

from careevidence.domain.dataset import DatasetSplit, OracleCase
from careevidence.domain.errors import ValidationError
from careevidence.domain.validation import require
from careevidence.ingestion.corpus import Corpus, narrative_texts
from careevidence.ingestion.splits import (
    NEAR_DUPLICATE_THRESHOLD,
    normalized_words,
    shingles,
    similar_pairs,
)
from careevidence.ingestion.synthea import Resource

_WORD = re.compile(r"[\w.-]+")
_LABEL_FIELDS = ("expected_requirements", "gold_evidence", "slice_tags", "template_family")


class LeakKind(StrEnum):
    SHARED_PATIENT = "shared_patient"
    SHARED_STYLE = "shared_style"
    SHARED_GROUP = "shared_group"
    UNASSIGNED_PATIENT = "unassigned_patient"
    DUPLICATE_TEXT = "duplicate_text"
    NEAR_DUPLICATE_TEXT = "near_duplicate_text"
    LABEL_IN_CONTENT = "label_in_content"


@dataclass(frozen=True, slots=True)
class LeakFinding:
    kind: LeakKind
    detail: str


@dataclass(frozen=True, slots=True)
class LeakageAudit:
    findings: tuple[LeakFinding, ...]
    max_cross_split_similarity: float


@dataclass(frozen=True, slots=True)
class _Text:
    source: str
    group: str
    words: tuple[str, ...]
    shingles: frozenset[tuple[str, ...]]


def _shared_keys(
    cases: tuple[OracleCase, ...], kind: LeakKind, key: Callable[[OracleCase], str]
) -> list[LeakFinding]:
    splits: dict[str, set[DatasetSplit]] = defaultdict(set)
    for case in cases:
        splits[key(case)].add(case.split)
    return [
        LeakFinding(kind, f"{value} is in {', '.join(sorted(found))}")
        for value, found in sorted(splits.items())
        if len(found) > 1
    ]


def _collect_texts(corpus: Corpus, group_of: Mapping[str, str]) -> list[_Text]:
    return [
        _Text(
            source=f"{r['resourceType']}/{r['id']}/_history/{r['meta']['versionId']}",
            group=group_of[bundle.patient_id],
            words=normalized_words(text),
            shingles=shingles(text),
        )
        for bundle in corpus.bundles
        if bundle.patient_id is not None and bundle.patient_id in group_of
        for r in bundle.resources
        for text in narrative_texts(r)
    ]


def _compare_texts(texts: list[_Text]) -> LeakageAudit:
    findings: list[LeakFinding] = []
    highest = 0.0
    for first, second, score in similar_pairs([(t.group, t.shingles) for t in texts]):
        left, right = texts[first], texts[second]
        highest = max(highest, score)
        if left.words == right.words:
            kind = LeakKind.DUPLICATE_TEXT
        elif score >= NEAR_DUPLICATE_THRESHOLD:
            kind = LeakKind.NEAR_DUPLICATE_TEXT
        else:
            continue
        findings.append(LeakFinding(kind, f"{left.source} ~ {right.source} ({score:.2f})"))
    return LeakageAudit(tuple(findings), highest)


def label_markers(cases: tuple[OracleCase, ...]) -> frozenset[str]:
    """Return every label text that must never appear in what a system reads."""
    markers = set(_LABEL_FIELDS)
    for case in cases:
        markers |= {case.case_id, case.template_family, case.source_group_id, case.policy_id}
        markers |= set(case.slice_tags)
        for expected in case.expected:
            markers.add(expected.requirement_id)
            markers |= {gold.evidence_id for gold in expected.gold_evidence}
    return frozenset(markers)


def _readable(resource: Resource) -> str:
    """Return a record as text, with its document decoded."""
    return "\n".join([json.dumps(resource, ensure_ascii=False), *narrative_texts(resource)])


def _labels_in_content(corpus: Corpus, markers: Set[str]) -> list[LeakFinding]:
    """Search each distinct word once, and look for the record only when a label is there.

    A label is one word made of ``_WORD`` characters, so it can only be inside such a word.
    """
    require(all(_WORD.fullmatch(marker) for marker in markers), "A label is a single word.")
    contents = [(r, _readable(r)) for bundle in corpus.bundles for r in bundle.resources]
    words = "\n".join({word for _, content in contents for word in _WORD.findall(content)})
    present = sorted(marker for marker in markers if marker in words)
    return [
        LeakFinding(LeakKind.LABEL_IN_CONTENT, f"{marker} in {r['resourceType']}/{r['id']}")
        for r, content in contents
        for marker in present
        if marker in content
    ]


def audit_leakage(
    corpus: Corpus,
    cases: tuple[OracleCase, ...],
    *,
    background: Mapping[str, DatasetSplit] | None = None,
    text_groups: Mapping[str, str] | None = None,
    extra_markers: Set[str] = frozenset(),
) -> LeakageAudit:
    """Check grouping, text overlap between splits and label text inside the corpus.

    ``background`` names the patients that have no case on purpose. ``text_groups`` gives the
    group of each patient when texts must differ between smaller groups than a split.
    """
    findings = [
        *_shared_keys(cases, LeakKind.SHARED_PATIENT, lambda c: c.patient_id),
        *_shared_keys(cases, LeakKind.SHARED_STYLE, lambda c: c.template_family),
        *_shared_keys(cases, LeakKind.SHARED_GROUP, lambda c: c.source_group_id),
    ]
    split_of = {**(background or {}), **{c.patient_id: c.split for c in cases}}
    in_corpus = {b.patient_id for b in corpus.bundles if b.patient_id is not None}
    findings += [
        LeakFinding(LeakKind.UNASSIGNED_PATIENT, patient_id)
        for patient_id in sorted(in_corpus ^ split_of.keys())
    ]
    groups = {patient: split.value for patient, split in split_of.items()}
    texts = _compare_texts(_collect_texts(corpus, text_groups or groups))
    markers = label_markers(cases) | extra_markers
    findings += [*texts.findings, *_labels_in_content(corpus, markers)]
    return LeakageAudit(tuple(findings), texts.max_cross_split_similarity)


def require_no_leakage(audit: LeakageAudit) -> None:
    if audit.findings:
        first = audit.findings[0]
        raise ValidationError(
            f"Dataset leakage: {len(audit.findings)} finding(s), first {first.kind}: {first.detail}"
        )
