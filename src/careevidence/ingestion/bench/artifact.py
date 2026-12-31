"""Turn the finished bench into files: labels, split manifest, hashes and a small sample.

Needs the ``docgen`` dependency group. The records and pages are not committed, because
they are large and one command builds them again. Their hashes are, so a change is always seen.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from careevidence.domain.bench import ABSENT_SLICES, BenchCase
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import ValidationError
from careevidence.ingestion.bench.audit import BackgroundPatient, audit_bench, require_sound
from careevidence.ingestion.bench.catalog import CLUSTERS
from careevidence.ingestion.bench.corpus import assemble, build_cluster
from careevidence.ingestion.bench.coverage import coverage_gaps, slice_counts
from careevidence.ingestion.bench.derive import derive_cluster
from careevidence.ingestion.bench.identity import SEED
from careevidence.ingestion.bench.labels import render_labels, render_tables
from careevidence.ingestion.bench.pages import (
    PLAIN_PAGE,
    Pages,
    page_file,
    render_page,
    source_tables,
)
from careevidence.ingestion.bench.plan import ClusterPlan, PageLayout
from careevidence.ingestion.bench.policies import load_bench_policies
from careevidence.ingestion.bench.records import reference_of
from careevidence.ingestion.bench.styles import load_styles
from careevidence.ingestion.corpus import Corpus, CorpusBundle, render_corpus
from careevidence.ingestion.leakage import audit_leakage
from careevidence.ingestion.splits import NEAR_DUPLICATE_THRESHOLD
from careevidence.ingestion.synthea import Resource
from careevidence.ingestion.validation import validate_corpus

VERSION = "0.2.0"
SPLITS = (DatasetSplit.TRAIN, DatasetSplit.SELECTION, DatasetSplit.CONFIRMATION)
_ABSENT_SPLITS = (DatasetSplit.TEST,)
_SAMPLE_SPLIT = DatasetSplit.TRAIN
_FILE_LIST = "manifests/files.sha256"


@dataclass(frozen=True, slots=True)
class Bench:
    """A bench that passed every check, before any file is written."""

    corpus: Corpus
    cases: tuple[BenchCase, ...]
    background: Mapping[str, BackgroundPatient]
    pages: Pages
    policies_sha256: str
    public_texts_sha256: str
    max_cluster_similarity: float
    max_cross_split_similarity: float

    def cases_of(self, split: DatasetSplit) -> tuple[BenchCase, ...]:
        return tuple(bench for bench in self.cases if bench.case.split is split)

    def documents(self) -> Iterator[tuple[CorpusBundle, Resource]]:
        for bundle in self.corpus.bundles:
            for resource in bundle.resources:
                if resource["resourceType"] == "DocumentReference":
                    yield bundle, resource


def build_bench(data_directory: Path, plans: Sequence[ClusterPlan] = CLUSTERS) -> Bench:
    """Build the open splits. A problem in the records, the labels or the coverage aborts it."""
    styles = load_styles(data_directory / "bench" / "styles")
    policies = load_bench_policies(data_directory)
    clusters = [build_cluster(plan, styles[plan.style_id]) for plan in plans]
    labelled = [derive_cluster(cluster, policies) for cluster in clusters]
    corpus = assemble(clusters)
    cases = tuple(bench for found in labelled for bench in found)
    background = {
        cluster.patient_id(patient.key): BackgroundPatient(found[0].cluster_id, cluster.plan.split)
        for cluster, found in zip(clusters, labelled, strict=True)
        for patient in cluster.plan.background
    }
    pages = {reference: page for cluster in clusters for reference, page in cluster.pages.items()}
    audit = audit_bench(corpus, cases, background, policies.registry, pages)
    require_sound(audit)
    if issues := validate_corpus(corpus, data_directory):
        raise ValidationError(f"The records have {len(issues)} problems. First: {issues[0]}")
    between_splits = audit_leakage(
        corpus,
        tuple(bench.case for bench in cases),
        background={patient: item.split for patient, item in background.items()},
    )
    bench = Bench(
        corpus=corpus,
        cases=cases,
        background=background,
        pages=pages,
        policies_sha256=policies.registry.sha256,
        public_texts_sha256=_sha256((data_directory / "bench" / "public_texts.json").read_bytes()),
        max_cluster_similarity=audit.max_cluster_similarity,
        max_cross_split_similarity=between_splits.max_cross_split_similarity,
    )
    for split in SPLITS:
        if gaps := coverage_gaps(split, bench.cases_of(split)):
            raise ValidationError(f"{split.value} is incomplete: {'; '.join(gaps)}")
    return bench


def render_content(bench: Bench) -> dict[str, bytes]:
    """Return what a system may read: the records and one page file for each document version."""
    records = {f"fhir/{path}": content for path, content in render_corpus(bench.corpus).items()}
    pages = {
        page_file(resource): render_page(
            resource, bench.pages.get(reference_of(resource), PLAIN_PAGE)
        )[0]
        for _, resource in bench.documents()
    }
    return records | pages


def render_artifact(bench: Bench, content: Mapping[str, bytes]) -> dict[str, bytes]:
    """Return the committed files. ``content`` is there as hashes, and as a small sample."""
    labels = {split: render_labels(bench.cases_of(split)) for split in SPLITS}
    resources = (r for bundle in bench.corpus.bundles for r in bundle.resources)
    tables = render_tables(source_tables(resources, bench.pages))
    file_list = "".join(
        f"{_sha256(data)}  {path}\n" for path, data in sorted(content.items())
    ).encode("utf-8")
    return {
        **{f"oracle/{split.value}.jsonl": data for split, data in labels.items()},
        "truth/tables.jsonl": tables,
        _FILE_LIST: file_list,
        "manifests/splits.json": _json(_split_manifest(bench, labels)),
        "manifests/manifest.json": _json(_bench_manifest(bench, content, file_list, tables)),
        **{f"sample/{path}": content[path] for path in _sample_paths(bench)},
    }


def _split_manifest(bench: Bench, labels: Mapping[DatasetSplit, bytes]) -> dict[str, Any]:
    """Return the manifest that ``careevidence.evaluation.cases`` reads. It has no other field."""
    return {
        "schema_version": 2,
        "corpus_sha256": bench.corpus.sha256,
        "policies_sha256": bench.policies_sha256,
        "grouped_by": ["patient", "template_family", "source_group", "identical_text"],
        "near_duplicate_threshold": NEAR_DUPLICATE_THRESHOLD,
        "max_cross_split_similarity": round(bench.max_cross_split_similarity, 4),
        "splits": {
            split.value: _members(bench.cases_of(split), _sha256(labels[split])) for split in SPLITS
        },
    }


def _members(cases: tuple[BenchCase, ...], oracle_sha256: str) -> dict[str, Any]:
    return {
        "groups": sorted({b.case.source_group_id for b in cases}),
        "patients": sorted({b.case.patient_id for b in cases}),
        "template_families": sorted({b.case.template_family for b in cases}),
        "cases": [b.case.case_id for b in cases],
        "oracle_sha256": oracle_sha256,
        "queries": {b.case.case_id: [q.query_id for q in b.queries] for b in cases if b.queries},
        "query_kinds": {
            q.query_id: {"wording": q.wording, "channel": q.channel}
            for b in cases
            for q in b.queries
        },
    }


def _bench_manifest(
    bench: Bench, content: Mapping[str, bytes], file_list: bytes, tables: bytes
) -> dict[str, Any]:
    """Return what section 8 of the case specification asks for and ``splits.json`` cannot hold."""
    (splitter_version,) = {b.chart.splitter_version for b in bench.cases}
    return {
        "schema_version": 1,
        "dataset": "careevidence-bench",
        "version": VERSION,
        "generator": "careevidence generate-bench",
        "seed": SEED,
        "splitter_version": splitter_version,
        "corpus_sha256": bench.corpus.sha256,
        "policies_sha256": bench.policies_sha256,
        "public_texts_sha256": bench.public_texts_sha256,
        "tables_sha256": _sha256(tables),
        "content": {
            "files": len(content),
            "bytes": sum(map(len, content.values())),
            "list": _FILE_LIST,
            "list_sha256": _sha256(file_list),
        },
        "max_cluster_similarity": round(bench.max_cluster_similarity, 4),
        "splits": {split.value: _split_summary(bench, split) for split in SPLITS},
        "absent_splits": sorted(split.value for split in _ABSENT_SPLITS),
        "absent_slices": sorted(tag.value for tag in ABSENT_SLICES),
        "reviewed_by_a_person": False,
    }


def _split_summary(bench: Bench, split: DatasetSplit) -> dict[str, Any]:
    cases = bench.cases_of(split)
    background = {p: item.cluster_id for p, item in bench.background.items() if item.split is split}
    clusters = {
        cluster_id: {
            "patients": sorted({b.case.patient_id for b in cases if b.cluster_id == cluster_id}),
            "background_patients": sorted(p for p, c in background.items() if c == cluster_id),
            "cases": [b.case.case_id for b in cases if b.cluster_id == cluster_id],
        }
        for cluster_id in sorted({b.cluster_id for b in cases})
    }
    return {
        "cases": len(cases),
        "queries": sum(len(b.queries) for b in cases),
        "clusters": clusters,
        "slices": {
            tag.value: {"cases": n.cases, "clusters": n.clusters, "queries": n.queries}
            for tag, n in slice_counts(cases).items()
            if tag not in ABSENT_SLICES
        },
    }


def _sample_paths(bench: Bench) -> tuple[str, ...]:
    """Choose one page of each layout, from the smallest chart that has it, with its records."""
    patients = {b.case.patient_id for b in bench.cases_of(_SAMPLE_SPLIT)}
    found: dict[PageLayout, list[tuple[int, str, str]]] = {layout: [] for layout in PageLayout}
    for bundle, resource in bench.documents():
        if bundle.patient_id in patients:
            layout = bench.pages.get(reference_of(resource), PLAIN_PAGE).layout
            entry = (len(bundle.resources), page_file(resource), f"fhir/{bundle.path}")
            found[layout].append(entry)
    chosen = [min(entries) for entries in found.values() if entries]
    return tuple(sorted({path for _, *paths in chosen for path in paths}))


def _json(payload: Mapping[str, Any]) -> bytes:
    return (json.dumps(payload, indent=1) + "\n").encode("utf-8")


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()
