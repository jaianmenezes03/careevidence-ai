"""Check a finished bench: the records and the labels, never the plan that wrote them.

These are the build checks of section 8 of the case specification. Coverage is apart, in
``coverage_gaps``, because a part of the bench can be correct and still be too small.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum

from careevidence.domain.bench import ABSENT_SLICES, BenchCase, EvidenceLabel, SliceTag
from careevidence.domain.dataset import DatasetSplit, OracleCase
from careevidence.domain.errors import ValidationError
from careevidence.domain.policy import PolicyRequirement
from careevidence.domain.validation import require
from careevidence.ingestion.bench.derive import (
    DENSE_CHART_CHUNKS,
    chart_chunks,
    source_sha256,
)
from careevidence.ingestion.bench.pages import PLAIN_PAGE, Pages, place_quotes
from careevidence.ingestion.bench.records import document_text, judge_readable
from careevidence.ingestion.corpus import Corpus, CorpusBundle, recorded_at, state_at
from careevidence.ingestion.leakage import LeakageAudit, audit_leakage
from careevidence.ingestion.oracle import resolve_json_path, review_request
from careevidence.ingestion.policies import PolicyRegistry
from careevidence.ingestion.splits import group_patients
from careevidence.ingestion.synthea import Resource


class BenchCheck(StrEnum):
    REPRODUCIBLE = "reproducible"
    CLUSTERS = "clusters"
    LEAKAGE = "leakage"
    QUOTES = "quotes"
    SCOPE = "scope"
    ANSWERS = "answers"
    DISTRACTORS = "distractors"
    DENSITY = "density"


@dataclass(frozen=True, slots=True)
class BenchFinding:
    check: BenchCheck
    detail: str


@dataclass(frozen=True, slots=True)
class BackgroundPatient:
    """A patient that only holds distractors. The manifest names every one."""

    cluster_id: str
    split: DatasetSplit


@dataclass(frozen=True, slots=True)
class BenchAudit:
    findings: tuple[BenchFinding, ...]
    max_cluster_similarity: float


@dataclass(frozen=True, slots=True)
class _Version:
    bundle: CorpusBundle
    resource: Resource


def compare_builds(
    first: Mapping[str, bytes], second: Mapping[str, bytes]
) -> tuple[BenchFinding, ...]:
    """Report every file that two builds of the same input wrote differently."""
    return tuple(
        BenchFinding(BenchCheck.REPRODUCIBLE, path)
        for path in sorted(first.keys() | second.keys())
        if first.get(path) != second.get(path)
    )


def audit_bench(
    corpus: Corpus,
    cases: tuple[BenchCase, ...],
    background: Mapping[str, BackgroundPatient],
    policies: PolicyRegistry,
    pages: Pages,
) -> BenchAudit:
    """Run every check on the content. The result is empty when the bench is sound."""
    leakage = _leakage(corpus, cases, background)
    versions = {
        f"{r['resourceType']}/{r['id']}/_history/{r['meta']['versionId']}": _Version(bundle, r)
        for bundle in corpus.bundles
        for r in bundle.resources
    }
    bundles = {b.patient_id: b for b in corpus.bundles if b.patient_id is not None}
    findings = [
        *_cluster_findings(cases, background),
        *(BenchFinding(BenchCheck.LEAKAGE, f"{f.kind}: {f.detail}") for f in leakage.findings),
    ]
    for bench in cases:
        bundle = bundles.get(bench.case.patient_id)
        if bundle is None or bundle.tenant_id != bench.case.tenant_id:
            detail = f"{bench.case.case_id}: its patient is not in its tenant"
            findings.append(BenchFinding(BenchCheck.SCOPE, detail))
            continue
        findings += _case_findings(bench, bundle, versions, policies, pages)
    return BenchAudit(tuple(findings), leakage.max_cross_split_similarity)


def require_sound(audit: BenchAudit) -> None:
    if audit.findings:
        first = audit.findings[0]
        raise ValidationError(
            f"The bench has {len(audit.findings)} problems. First: {first.check}: {first.detail}"
        )


def _leakage(
    corpus: Corpus, cases: tuple[BenchCase, ...], background: Mapping[str, BackgroundPatient]
) -> LeakageAudit:
    clusters = {patient: item.cluster_id for patient, item in background.items()}
    clusters |= {bench.case.patient_id: bench.cluster_id for bench in cases}
    queries = {query.query_id for bench in cases for query in bench.queries}
    return audit_leakage(
        corpus,
        tuple(bench.case for bench in cases),
        background={patient: item.split for patient, item in background.items()},
        text_groups=clusters,
        extra_markers=queries | {tag.value for tag in SliceTag if tag not in ABSENT_SLICES},
    )


def _cluster_findings(
    cases: tuple[BenchCase, ...], background: Mapping[str, BackgroundPatient]
) -> Iterator[BenchFinding]:
    """A cluster is exactly one connected group, and its background patients follow it."""
    links: dict[str, set[str]] = defaultdict(set)
    named: dict[str, set[str]] = defaultdict(set)
    split_of: dict[str, DatasetSplit] = {}
    for bench in cases:
        case = bench.case
        links[case.patient_id] |= {f"style {case.template_family}", f"group {case.source_group_id}"}
        named[case.patient_id].add(bench.cluster_id)
        split_of[bench.cluster_id] = case.split
    owners: dict[str, int] = defaultdict(int)
    for group in group_patients(links):
        found = sorted({cluster for patient in group for cluster in named[patient]})
        if len(found) > 1:
            yield BenchFinding(BenchCheck.CLUSTERS, f"linked: {', '.join(found)}")
        for cluster in found:
            owners[cluster] += 1
    for cluster, count in sorted(owners.items()):
        if count > 1:
            yield BenchFinding(BenchCheck.CLUSTERS, f"{cluster} has {count} separate groups")
    for patient, item in sorted(background.items()):
        if patient in named:
            yield BenchFinding(BenchCheck.CLUSTERS, f"{patient} is background and has a case")
        if split_of.get(item.cluster_id) is not item.split:
            yield BenchFinding(BenchCheck.CLUSTERS, f"{patient} is not in the split of its cluster")


def _case_findings(
    bench: BenchCase,
    bundle: CorpusBundle,
    versions: Mapping[str, _Version],
    policies: PolicyRegistry,
    pages: Pages,
) -> Iterator[BenchFinding]:
    case = bench.case
    for label in bench.evidence:
        source = versions.get(str(label.gold.reference))
        if source is None:
            yield BenchFinding(BenchCheck.QUOTES, f"{label.gold.evidence_id}: no such version")
            continue
        yield from _evidence_findings(label, source, case, pages)
    for item in bench.distractors:
        if str(item.reference) not in versions:
            detail = f"{case.case_id}: {item.reference} does not exist"
            yield BenchFinding(BenchCheck.DISTRACTORS, detail)
    records = state_at(bundle, case.as_of)
    yield from _answer_findings(bench, records, policies)
    chart = chart_chunks(records, pages)
    if chart != bench.chart:
        yield BenchFinding(BenchCheck.DENSITY, f"{case.case_id}: {chart.chunks} chunks counted")
    dense = SliceTag.DENSE_CHART.value in case.slice_tags
    if dense != (chart.chunks > DENSE_CHART_CHUNKS):
        yield BenchFinding(BenchCheck.DENSITY, f"{case.case_id}: wrong density tag")


def _evidence_findings(
    label: EvidenceLabel, source: _Version, case: OracleCase, pages: Pages
) -> Iterator[BenchFinding]:
    name, resource = label.gold.evidence_id, source.resource
    try:
        resolve_json_path(resource, label.gold.json_path)
        if label.is_text:
            label.require_exact(document_text(resource))
            page = pages.get(label.gold.reference, PLAIN_PAGE)
            require(label == place_quotes(label, resource, page), "A quote is at another place.")
    except ValidationError as error:
        yield BenchFinding(BenchCheck.QUOTES, f"{name}: {error}")
    if label.source_sha256 != source_sha256(resource):
        yield BenchFinding(BenchCheck.QUOTES, f"{name}: the source has another hash")
    owner = (source.bundle.tenant_id, source.bundle.patient_id)
    if owner != (case.tenant_id, case.patient_id):
        yield BenchFinding(BenchCheck.SCOPE, f"{name}: the source belongs to another patient")
    if recorded_at(resource) > case.as_of:
        yield BenchFinding(BenchCheck.SCOPE, f"{name}: the source was recorded after the review")


def _answer_findings(
    bench: BenchCase, records: list[Resource], policies: PolicyRegistry
) -> Iterator[BenchFinding]:
    """Judge every requirement again, so nothing valid is left out and nothing else is gold."""
    case = bench.case
    revision = policies.resolve(case.policy_id, case.as_of)
    if case.policy_revision != (None if revision is None else revision.revision):
        yield BenchFinding(BenchCheck.ANSWERS, f"{case.case_id}: another policy revision applies")
        return
    requirements: tuple[PolicyRequirement, ...] = ()
    if revision is not None and not case.must_abstain:
        requirements = revision.requirements
    if [r.requirement_id for r in requirements] != [e.requirement_id for e in case.expected]:
        yield BenchFinding(BenchCheck.ANSWERS, f"{case.case_id}: other requirements apply")
        return
    review = review_request(records, case.request_id)
    for requirement, expected in zip(requirements, case.expected, strict=True):
        name = f"{case.case_id}: {requirement.requirement_id}"
        status, candidates = judge_readable(review, requirement)
        valid = {
            f"{c.resource['resourceType']}/{c.resource['id']}/_history/"
            f"{c.resource['meta']['versionId']}"
            for c in candidates
        }
        if status is not expected.status:
            yield BenchFinding(BenchCheck.ANSWERS, f"{name} is {status.value}")
        if valid != {str(gold.reference) for gold in expected.gold_evidence}:
            yield BenchFinding(BenchCheck.ANSWERS, f"{name} has other valid sources")
        for item in bench.distractors:
            if item.requirement_id == requirement.requirement_id and str(item.reference) in valid:
                yield BenchFinding(BenchCheck.DISTRACTORS, f"{name}: {item.reference} satisfies it")
