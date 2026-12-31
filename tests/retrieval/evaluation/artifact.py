"""Open the committed CareEvidenceBench, and build again the records that it holds only as hashes.

It lives in ``tests``, because no production package may import ``careevidence.evaluation``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from careevidence.adapters.fhir.projection import project
from careevidence.domain.bench import BenchCase, SourceTable
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.documents import ParsedDocument
from careevidence.domain.fhir import FhirReference
from careevidence.domain.validation import require
from careevidence.evaluation.corpus_sources import corpus_sources
from careevidence.evaluation.sources import Source
from careevidence.ingestion.bench.catalog import CLUSTERS
from careevidence.ingestion.bench.corpus import BuiltCluster, assemble, build_cluster
from careevidence.ingestion.bench.labels import parse_tables
from careevidence.ingestion.bench.pages import PLAIN_PAGE, Pages, parsed_page
from careevidence.ingestion.bench.records import reference_of
from careevidence.ingestion.bench.styles import load_styles
from careevidence.ingestion.chunking import SplitterConfig
from careevidence.ingestion.corpus import Corpus
from careevidence.retrieval.contracts import IndexedChunk
from tests.retrieval.builders import fixture_chunks, fixture_texts
from tests.retrieval.evaluation.bench import load_bench


@dataclass(frozen=True, slots=True)
class BenchPin:
    """The only artifact that an evaluation may read. ADR-031 records the same values."""

    version: str
    manifest_sha256: str
    splits_sha256: str


PINNED = BenchPin(
    version="0.2.0",
    manifest_sha256="f6dd270b0bc64303a3a6925866287739563c7fceaa7cf0c846b5add1ddaef003",
    splits_sha256="fd4c32c480a20c3f41e953e15479e422daebe72b31a68792dc46ac8a66dee4eb",
)


@dataclass(frozen=True, slots=True)
class BenchCorpus:
    """Every document version: its text, what a perfect reader finds on its page, its chunks.

    ``sources`` says who owns every document and when it applies, for the safety scorers.
    """

    sha256: str
    texts: Mapping[FhirReference, str]
    pages: Mapping[FhirReference, ParsedDocument]
    layouts: Pages
    chunks: tuple[IndexedChunk, ...]
    sources: tuple[Source, ...]


@dataclass(frozen=True, slots=True)
class BenchArtifact:
    """The labels of the named splits, and the records and tables of all of them."""

    cases: tuple[BenchCase, ...]
    corpus: BenchCorpus
    tables: tuple[SourceTable, ...]


def read_corpus(clusters: Iterable[BuiltCluster]) -> BenchCorpus:
    """Chunk every document of the clusters, as its page shows it."""
    clusters = tuple(clusters)
    corpus = assemble(clusters)
    layouts = {ref: page for cluster in clusters for ref, page in cluster.pages.items()}
    pages = {
        reference_of(resource): parsed_page(
            resource, layouts.get(reference_of(resource), PLAIN_PAGE)
        )
        for bundle in corpus.bundles
        for resource in bundle.resources
        if resource["resourceType"] == "DocumentReference"
    }
    chunks = fixture_chunks(corpus, lambda resource: pages[reference_of(resource)])
    documents = Corpus(
        tuple(
            replace(
                bundle,
                resources=tuple(
                    resource
                    for resource in bundle.resources
                    if resource["resourceType"] == "DocumentReference"
                ),
            )
            for bundle in corpus.bundles
        )
    )
    sources = corpus_sources(documents, lambda resource: project(resource).pointer)
    return BenchCorpus(corpus.sha256, fixture_texts(corpus), pages, layouts, tuple(chunks), sources)


def open_artifact(
    data_directory: Path, splits: Collection[DatasetSplit], pin: BenchPin = PINNED
) -> BenchArtifact:
    """Read the pinned artifact. Records that differ from the ones it was made of are refused.

    Only the labels of the named splits are opened. The records of every split are built, because
    one hash covers them all.
    """
    directory = data_directory / "bench" / "artifact"
    content = (directory / "manifests" / "manifest.json").read_bytes()
    manifest = json.loads(content)
    require(manifest["version"] == pin.version, "The bench has an unexpected version.")
    require(_sha256(content) == pin.manifest_sha256, "The bench manifest is not the pinned one.")
    cases = load_bench(directory, splits, manifest_sha256=pin.splits_sha256)
    tables = (directory / "truth" / "tables.jsonl").read_bytes()
    require(_sha256(tables) == manifest["tables_sha256"], "The tables do not match the manifest.")
    require(
        SplitterConfig().version == manifest["splitter_version"],
        "The bench was made for another splitter.",
    )
    styles = load_styles(data_directory / "bench" / "styles")
    corpus = read_corpus(build_cluster(plan, styles[plan.style_id]) for plan in CLUSTERS)
    require(corpus.sha256 == manifest["corpus_sha256"], "The records do not match the manifest.")
    return BenchArtifact(cases, corpus, parse_tables(tables))


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()
