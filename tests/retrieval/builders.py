"""Small builders and an exact in-memory retriever. Never a source of reported metrics."""

from __future__ import annotations

import base64
import hashlib
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime

from careevidence.adapters.fhir.projection import project
from careevidence.domain.documents import (
    BlockKind,
    ChildChunk,
    DocumentBlock,
    DocumentVersion,
    NormalizedBox,
    PageFrame,
    ParsedDocument,
    TextSpan,
)
from careevidence.domain.fhir import FhirReference, ResourceType, SourcePointer, from_fhir_id
from careevidence.ingestion.chunking import count_regex_tokens, split_document
from careevidence.ingestion.corpus import Corpus
from careevidence.ingestion.synthea import Resource
from careevidence.retrieval.contracts import Hit, IndexedChunk, Leg, LegResult, SearchQuery
from careevidence.retrieval.scope import (
    PatientSearchScope,
    PatientSource,
    PolicySearchScope,
    SearchScope,
    Source,
    Visibility,
    superseded_times,
)

# Fixture text has no layout yet (H2 T8). This box only satisfies the parser contract; it is
# never used as a citation.
_NO_LAYOUT = NormalizedBox(0, 0, 1, 1)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def pointer(
    document: str, version: int, recorded_at: datetime, effective_at: datetime | None
) -> SourcePointer:
    reference = FhirReference(ResourceType.DOCUMENT_REFERENCE, document, str(version))
    return SourcePointer(reference, "test", sha(f"{document}{version}"), recorded_at, effective_at)


def indexed(name: str, source: Source, text: str = "signed referral form") -> IndexedChunk:
    chunk = ChildChunk(
        chunk_id=name,
        parent_id=f"parent_{name}",
        sibling_order=0,
        text=text,
        sources=(TextSpan("block_1", 0, len(text)),),
        chunk_hash=sha(name + text),
        splitter_version="test",
        token_count=count_regex_tokens(text),
    )
    return IndexedChunk(chunk, source)


def text_blocks(text: str) -> list[tuple[str, int, str]]:
    """Name each paragraph and say where it starts in the whole text."""
    found: list[tuple[int, str]] = []
    start = 0
    for paragraph in text.split("\n\n"):
        if paragraph.strip():
            found.append((start, paragraph))
        start += len(paragraph) + 2
    return [(f"block_{i}", place, paragraph) for i, (place, paragraph) in enumerate(found)]


def fixture_texts(corpus: Corpus) -> dict[FhirReference, str]:
    """Give the decoded text of every document version of a corpus."""
    return {
        project(resource).pointer.reference: base64.b64decode(
            resource["content"][0]["attachment"]["data"]
        ).decode("utf-8")
        for bundle in corpus.bundles
        if bundle.patient_id is not None
        for resource in bundle.resources
        if resource["resourceType"] == ResourceType.DOCUMENT_REFERENCE
    }


def paragraphs(resource: Resource) -> ParsedDocument:
    """Read a document as one block for each paragraph of its text."""
    text = base64.b64decode(resource["content"][0]["attachment"]["data"]).decode("utf-8")
    blocks = tuple(
        DocumentBlock(name, BlockKind.PARAGRAPH, 1, _NO_LAYOUT, paragraph)
        for name, _, paragraph in text_blocks(text)
    )
    return ParsedDocument("fixture-text", (PageFrame(1, 1, 1),), blocks)


def fixture_chunks(
    corpus: Corpus, parse: Callable[[Resource], ParsedDocument] = paragraphs
) -> list[IndexedChunk]:
    """Chunk every document version of a corpus with the real splitter."""
    items: list[IndexedChunk] = []
    for bundle in corpus.bundles:
        if bundle.patient_id is None:
            continue
        documents: dict[
            str, list[tuple[SourcePointer, str, frozenset[FhirReference], Resource]]
        ] = {}
        for resource in bundle.resources:
            if resource["resourceType"] != ResourceType.DOCUMENT_REFERENCE:
                continue
            view = project(resource)
            documents.setdefault(resource["id"], []).append(
                (
                    view.pointer,
                    dict(view.attributes)["code"],
                    frozenset(r for r in view.links if r.resource_type is ResourceType.ENCOUNTER),
                    resource,
                )
            )
        for resource_id, versions in documents.items():
            ends = superseded_times(v[0] for v in versions)
            for found, document_type, encounters, resource in versions:
                source = PatientSource(
                    tenant_id=bundle.tenant_id,
                    patient_id=bundle.patient_id,
                    pointer=found,
                    document_type=document_type,
                    superseded_at=ends[found.reference],
                    encounters=encounters,
                )
                version = DocumentVersion(
                    tenant_id=bundle.tenant_id,
                    patient_id=bundle.patient_id,
                    document_id=from_fhir_id(resource_id),
                    version_id=f"v{found.reference.version}",
                    content_sha256=found.content_sha256,
                    media_type="text/plain",
                    size_bytes=resource["content"][0]["attachment"]["size"],
                    recorded_at=found.recorded_at,
                    effective_at=found.effective_at,
                )
                items += [
                    IndexedChunk(child, source)
                    for parent in split_document(version, parse(resource))
                    for child in parent.children
                ]
    return items


class ExactRetriever[S: (PatientSearchScope, PolicySearchScope)]:
    """Scores every authorized chunk: shared words, or shared letter triples for "dense"."""

    def __init__(self, items: Iterable[IndexedChunk]) -> None:
        self._items = tuple(items)

    def search(self, scope: S, query: SearchQuery, leg: Leg, limit: int) -> LegResult:
        wanted = self._features(query.text, leg)
        hits = [
            Hit(item, len(wanted & self._features(item.chunk.text, leg)) / len(wanted))
            for item in self._items
            if scope.visibility(item.source) in {Visibility.VISIBLE, Visibility.UNDATED}
            and query.matches(item.source)
        ]
        found = sorted(
            (h for h in hits if h.score > 0), key=lambda h: (-h.score, h.item.chunk.chunk_id)
        )
        return LegResult(scope, query, leg, "exact-test", "test_1", tuple(found[:limit]))

    def siblings(self, scope: SearchScope, parent_id: str) -> Sequence[IndexedChunk]:
        return [
            item
            for item in self._items
            if scope.visibility(item.source) in {Visibility.VISIBLE, Visibility.UNDATED}
            and item.chunk.parent_id == parent_id
        ]

    @staticmethod
    def _features(text: str, leg: Leg) -> frozenset[str]:
        lowered = text.lower()
        if leg is Leg.LEXICAL:
            return frozenset(lowered.split())
        return frozenset(lowered[i : i + 3] for i in range(max(1, len(lowered) - 2)))


class HashEncoder:
    """Deterministic stand-in for a model. Its vectors mean nothing, so no metric may use it."""

    def __init__(self, model_id: str = "hash@1", dimension: int = 4) -> None:
        self.model_id = model_id
        self.dimension = dimension
        self.calls: list[list[str]] = []

    def encode_query(self, text: str) -> tuple[float, ...]:
        return self._vector(text)

    def encode_passages(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        self.calls.append(list(texts))
        return tuple(self._vector(text) for text in texts)

    def _vector(self, text: str) -> tuple[float, ...]:
        raw = [byte + 1.0 for byte in hashlib.sha256(text.encode()).digest()[: self.dimension]]
        length = sum(v * v for v in raw) ** 0.5
        return tuple(v / length for v in raw)
