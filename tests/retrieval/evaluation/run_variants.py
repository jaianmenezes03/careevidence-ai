"""Run R0, R1 and R2 over one open split on a real OpenSearch, and write what was measured.

git status --porcelain=v2 --branch | uv run --group search \\
    python -m tests.retrieval.evaluation.run_variants MODEL_DIR OUTPUT [SPLIT]

Run ``uv run poe search-up`` first. SPLIT is ``selection``, or ``train`` to try the command.
It is never part of the gate. It uses its own indexes and removes them at the end.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import uuid4

from careevidence.adapters.search.encoder import load_encoder
from careevidence.adapters.search.opensearch import OpenSearchClient, open_opensearch
from careevidence.adapters.search.opensearch_documents import IndexKind
from careevidence.adapters.search.opensearch_index import OpenSearchIndexStore
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.validation import require
from careevidence.evaluation.contracts import CandidateManifest, Origin
from careevidence.evaluation.sources import SourceCatalog
from careevidence.retrieval.contracts import MAX_QUERY_CHARS, SearchQuery
from careevidence.retrieval.embeddings import InMemoryEmbeddingCache
from careevidence.retrieval.index_lifecycle import IndexManifest, IndexPublisher, SmokeQuery
from careevidence.retrieval.manifest import RetrievalManifest, build_service, load_manifest
from careevidence.retrieval.ports import EncoderPort
from careevidence.retrieval.scope import PatientSearchScope, PatientSource, Visibility
from tests.contract.fhir_contract import FIXTURE_DIR, scope_for
from tests.retrieval.evaluation.artifact import PINNED, BenchArtifact, open_artifact
from tests.retrieval.evaluation.bench import bench_questions
from tests.retrieval.evaluation.executions import RunIdentity
from tests.retrieval.evaluation.pages import page_places
from tests.retrieval.evaluation.quality import (
    MEASURED_SPLITS,
    PairedReport,
    VariantRun,
    measure,
    pair,
)

ROOT = FIXTURE_DIR.parents[2]
BASELINE = "r2-hybrid"
VARIANTS = ("r0-bm25", "r1-dense", BASELINE)


@dataclass(frozen=True, slots=True)
class RunSource:
    """Whether the encoder is the real one, and the commit that ran."""

    origin: Origin
    code_sha: str


@dataclass(frozen=True, slots=True)
class Measured:
    """All variants over one index. Every pair has R2 as its baseline."""

    index: IndexManifest
    runs: tuple[VariantRun, ...]
    pairs: tuple[PairedReport, ...]


def run_variants(
    client: OpenSearchClient,
    encoder: EncoderPort,
    bench: BenchArtifact,
    manifests: Sequence[RetrievalManifest],
    source: RunSource,
) -> Measured:
    """Publish one index with the whole corpus, ask every variant, and remove the index."""
    chunks = bench.corpus.chunks
    index = IndexManifest.of(chunks)
    alias = f"h3-t9-{uuid4().hex[:12]}"
    store: OpenSearchIndexStore[PatientSearchScope] = OpenSearchIndexStore(
        client, alias, IndexKind.PATIENT, encoder
    )
    try:
        publisher = IndexPublisher(store, encoder, InMemoryEmbeddingCache())
        name = publisher.publish("b1", chunks, [_smoke(bench)])
        reader = store.reader(name)
        places = page_places(bench.corpus.texts, bench.corpus.pages, bench.tables)
        catalog = SourceCatalog(bench.corpus.sources)
        questions = bench_questions(bench.cases)
        runs = {}
        for manifest in manifests:
            candidate = CandidateManifest(
                candidate_id=manifest.name,
                code_sha=source.code_sha,
                config_sha256=manifest.sha256(),
                embedding_revision=encoder.model_id,
                index_revision=name,
            )
            runs[manifest.name] = measure(
                build_service(manifest, reader, reader, index=index, encoder=encoder),
                questions,
                RunIdentity(source.origin, PINNED.version, candidate, f"{alias}/{manifest.name}"),
                sources=catalog,
                block_places=places,
            )
    finally:
        for left in store.names():
            store.drop(left)
    types = {
        item.source.pointer.reference: item.source.document_type
        for item in chunks
        if isinstance(item.source, PatientSource)
    }
    pairs = tuple(
        pair(runs[BASELINE], run, document_types=types)
        for name, run in runs.items()
        if name != BASELINE
    )
    return Measured(index, tuple(runs.values()), pairs)


def _smoke(bench: BenchArtifact) -> SmokeQuery[PatientSearchScope]:
    """Search for the only chunk of the smallest chart, so both legs must find it."""
    smallest = min(bench.cases, key=lambda case: (case.chart.chunks, case.case.case_id)).case
    scope = PatientSearchScope(scope_for(smallest.patient_id, smallest.tenant_id), smallest.as_of)
    item = next(i for i in bench.corpus.chunks if scope.visibility(i.source) is Visibility.VISIBLE)
    return SmokeQuery(scope, SearchQuery(item.chunk.text[:MAX_QUERY_CHARS]), item.chunk.chunk_id)


def as_record(measured: Measured, source: RunSource, split: DatasetSplit) -> dict[str, object]:
    """Everything needed to check the numbers again, without the text of any document."""
    return {
        "schema_version": 1,
        "origin": source.origin.value,
        "code_sha": source.code_sha,
        "split": split.value,
        "bench": asdict(PINNED),
        "index": asdict(measured.index),
        "pairs": [asdict(report) for report in measured.pairs],
        "runs": [
            {
                "name": run.name,
                "unsafe": run.unsafe,
                "degraded_share": run.degraded_share,
                "answers": [
                    {
                        "query_id": answer.question.query.query_id,
                        "is_primary": answer.question.is_primary,
                        "is_safe": answer.is_safe,
                        "degraded": answer.degraded,
                        "latency_ms": round(answer.latency_ms, 3),
                        "candidate_sha256": next(iter(answer.scores.values())).candidate_sha256,
                        "scores": _values(answer.scores),
                    }
                    for answer in run.answers
                ],
            }
            for run in measured.runs
        ],
    }


def _values(scores: Mapping[str, object]) -> dict[str, object]:
    return {name: getattr(score, "value", None) for name, score in scores.items()}


def committed_code(status: str) -> str:
    """Read the commit from ``git status --porcelain=v2 --branch``.

    A changed tree has no commit, so its numbers are refused.
    """
    lines = status.splitlines()
    require(all(line.startswith("# ") for line in lines), "Commit the changes first.")
    found = [line.split()[-1] for line in lines if line.startswith("# branch.oid ")]
    require(len(found) == 1, "Send the output of git status to this command.")
    return found[0]


def main(model_directory: Path, output: Path, split: DatasetSplit) -> None:
    require(split in MEASURED_SPLITS, "Only train and selection can be measured here.")
    require(not output.exists(), "The output exists. A measurement is never overwritten.")
    source = RunSource(Origin.MEASURED, committed_code(sys.stdin.read()))
    manifests = [load_manifest(ROOT / "config" / "retrieval" / f"{name}.json") for name in VARIANTS]
    bench = open_artifact(ROOT / "data", (split,))
    encoder = load_encoder(model_directory)
    url = f"http://127.0.0.1:{os.environ.get('OPENSEARCH_PORT', '9200')}"
    with open_opensearch(url) as client:
        measured = run_variants(client, encoder, bench, manifests, source)
    record = as_record(measured, source, split)
    output.write_text(json.dumps(record, indent=2, default=str) + "\n", encoding="utf-8")
    sys.stdout.write(f"{output}: {len(measured.runs)} variants on {split.value}\n")


if __name__ == "__main__":
    main(
        Path(sys.argv[1]),
        Path(sys.argv[2]),
        DatasetSplit(sys.argv[3]) if len(sys.argv) > 3 else DatasetSplit.SELECTION,
    )
