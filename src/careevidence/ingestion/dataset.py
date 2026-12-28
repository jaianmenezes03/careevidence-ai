"""Build the complete H1 dataset: corpus, oracle and split manifest."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from careevidence.domain.dataset import DatasetSplit, OracleCase
from careevidence.ingestion.corpus import (
    Corpus,
    build_corpus,
    load_corpus_inputs,
    narrative_texts,
    render_corpus,
)
from careevidence.ingestion.leakage import LeakageAudit, audit_leakage, require_no_leakage
from careevidence.ingestion.oracle import SplitAssignment, derive_oracle, render_oracle
from careevidence.ingestion.policies import PolicyRegistry, load_policy_registry
from careevidence.ingestion.scenarios import template_family_of
from careevidence.ingestion.splits import (
    NEAR_DUPLICATE_THRESHOLD,
    assign_splits,
    group_patients,
    normalized_words,
)

# Patients per split, fixed before any evaluation (ADR-013).
SPLIT_TARGETS: Mapping[DatasetSplit, int] = {
    DatasetSplit.TRAIN: 6,
    DatasetSplit.SELECTION: 2,
    DatasetSplit.CONFIRMATION: 2,
    DatasetSplit.TEST: 2,
}


@dataclass(frozen=True, slots=True)
class Dataset:
    corpus: Corpus
    policies: PolicyRegistry
    cases: tuple[OracleCase, ...]
    audit: LeakageAudit


def _patient_links(corpus: Corpus) -> dict[str, set[str]]:
    """Link patients through writing style and through any identical narrative text."""
    links: dict[str, set[str]] = {}
    for bundle in corpus.bundles:
        if bundle.patient_id is None:
            continue
        number = int(bundle.patient_id.rsplit("_", 1)[1])
        texts = {
            "text:" + " ".join(normalized_words(text))
            for resource in bundle.resources
            for text in narrative_texts(resource)
        }
        links[bundle.patient_id] = {f"style:{template_family_of(number)}", *texts}
    return links


def _assign(corpus: Corpus) -> dict[str, SplitAssignment]:
    groups = group_patients(_patient_links(corpus))
    splits = assign_splits(groups, SPLIT_TARGETS)
    return {
        patient: SplitAssignment(f"group_syn_{index:02d}", splits[patient])
        for index, group in enumerate(groups, start=1)
        for patient in group
    }


def build_dataset(data_directory: Path) -> Dataset:
    """Build and audit the dataset; any leakage aborts the build."""
    corpus = build_corpus(load_corpus_inputs(data_directory))
    policies = load_policy_registry(data_directory / "policies")
    cases = derive_oracle(corpus, policies, _assign(corpus))
    audit = audit_leakage(corpus, cases)
    require_no_leakage(audit)
    return Dataset(corpus, policies, cases, audit)


def _split_manifest(dataset: Dataset, oracle_files: Mapping[str, bytes]) -> bytes:
    splits = {}
    for split in SPLIT_TARGETS:
        cases = [c for c in dataset.cases if c.split is split]
        splits[split.value] = {
            "groups": sorted({c.source_group_id for c in cases}),
            "patients": sorted({c.patient_id for c in cases}),
            "template_families": sorted({c.template_family for c in cases}),
            "cases": [c.case_id for c in cases],
            "oracle_sha256": hashlib.sha256(oracle_files[f"{split.value}.jsonl"]).hexdigest(),
        }
    manifest = {
        "schema_version": 1,
        "corpus_sha256": dataset.corpus.sha256,
        "policies_sha256": dataset.policies.sha256,
        "grouped_by": ["patient", "template_family", "identical_text"],
        "near_duplicate_threshold": NEAR_DUPLICATE_THRESHOLD,
        "max_cross_split_similarity": round(dataset.audit.max_cross_split_similarity, 4),
        "splits": splits,
    }
    return (json.dumps(manifest, indent=2) + "\n").encode("utf-8")


def render_dataset(dataset: Dataset) -> dict[str, bytes]:
    """Render every generated file, keyed by path relative to the fixture directory."""
    oracle_files = render_oracle(dataset.cases)
    return {
        **{f"fhir/{path}": content for path, content in render_corpus(dataset.corpus).items()},
        **{f"oracle/{path}": content for path, content in oracle_files.items()},
        "manifests/splits.json": _split_manifest(dataset, oracle_files),
    }
