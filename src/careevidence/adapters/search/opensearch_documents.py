"""How chunks, scopes and queries are written in OpenSearch. Pure functions, no connection."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any, assert_never

from careevidence.domain.documents import ChildChunk, RowSpan, TextSpan
from careevidence.domain.errors import CareEvidenceError, UpstreamDataError
from careevidence.domain.fhir import FhirReference, SourcePointer
from careevidence.retrieval.contracts import IndexedChunk, SearchQuery
from careevidence.retrieval.embeddings import EmbeddedChunk, VectorSpace
from careevidence.retrieval.index_lifecycle import Withdrawal
from careevidence.retrieval.scope import (
    PatientSearchScope,
    PatientSource,
    PolicySource,
    SearchScope,
    Source,
)

type Json = dict[str, Any]

# Change it with the mapping, so an old index is refused instead of misread.
SCHEMA_VERSION = 1
VECTOR = "vector"
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_MICROSECOND = timedelta(microseconds=1)

_KEYWORD: Json = {"type": "keyword"}
_INSTANT: Json = {"type": "long"}  # microseconds; the date type drops them and moves the limits
_STORED: Json = {"type": "keyword", "index": False, "doc_values": False}
_CHUNK_FIELDS: Json = {
    "chunk_id": _KEYWORD,
    "parent_id": _KEYWORD,
    "sibling_order": {"type": "integer"},
    "text": {"type": "text"},
    "spans": {"type": "object", "enabled": False},
    "chunk_hash": _STORED,
    "splitter_version": _STORED,
    "token_count": {"type": "integer", "index": False},
    "content_sha256": _STORED,
}


class IndexKind(StrEnum):
    """Patient records and public policies never share an index."""

    PATIENT = "patient"
    POLICY = "policy"

    @classmethod
    def of_scope(cls, scope: SearchScope) -> IndexKind:
        return cls.PATIENT if isinstance(scope, PatientSearchScope) else cls.POLICY

    @classmethod
    def of_source(cls, source: Source) -> IndexKind:
        return cls.PATIENT if isinstance(source, PatientSource) else cls.POLICY


_SOURCE_FIELDS: Mapping[IndexKind, Json] = {
    IndexKind.PATIENT: {
        "tenant_id": _KEYWORD,
        "patient_id": _KEYWORD,
        "reference": _KEYWORD,
        "source_system": _STORED,
        "document_type": _KEYWORD,
        "encounters": _KEYWORD,
        "recorded_at": _INSTANT,
        "effective_at": _INSTANT,
        "superseded_at": _INSTANT,
    },
    IndexKind.POLICY: {
        "policy_id": _KEYWORD,
        "revision": _KEYWORD,
        "section": _KEYWORD,
        "effective_from": _INSTANT,
        "effective_to": _INSTANT,
    },
}


def index_meta(kind: IndexKind, space: VectorSpace) -> Json:
    """What a reader checks before it trusts an index."""
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": kind.value,
        "model_id": space.model_id,
        "dimension": space.dimension,
    }


def index_body(kind: IndexKind, space: VectorSpace, build: Json | None = None) -> Json:
    """Settings and mapping. ``build`` is kept in the index and never searched."""
    vector = {
        "type": "knn_vector",
        "dimension": space.dimension,
        "method": {
            "name": "hnsw",
            "engine": "faiss",
            "space_type": "innerproduct",  # equal to cosine, because every vector has length 1
            "parameters": {"m": 16, "ef_construction": 128},
        },
    }
    return {
        "settings": {"index": {"knn": True, "number_of_shards": 1, "number_of_replicas": 0}},
        "mappings": {
            "dynamic": "strict",
            "_meta": index_meta(kind, space) | ({} if build is None else {"build": build}),
            "properties": {**_CHUNK_FIELDS, **_SOURCE_FIELDS[kind], VECTOR: vector},
        },
    }


def scope_filter(scope: SearchScope) -> Json:
    """The same rule as ``scope.visibility``, applied by the engine before ranking."""
    now = _micros(scope.as_of)
    if isinstance(scope, PatientSearchScope):
        return {
            "filter": [
                {"term": {"tenant_id": scope.patient.tenant_id}},
                {"term": {"patient_id": scope.patient.patient_id}},
                {"range": {"recorded_at": {"lte": now}}},
            ],
            # A missing date must pass: the version is still current, or its date is unknown.
            "must_not": [
                {"range": {"superseded_at": {"lte": now}}},
                {"range": {"effective_at": {"gt": now}}},
            ],
        }
    return {
        "filter": [
            {"term": {"policy_id": scope.policy_id}},
            {"term": {"revision": scope.revision}},
            {"range": {"effective_from": {"lte": now}}},
        ],
        "must_not": [{"range": {"effective_to": {"lte": now}}}],
    }


def search_filter(scope: SearchScope, query: SearchQuery) -> Json:
    """Scope plus the filters of the query. A policy index has neither field, so none match."""
    clauses = scope_filter(scope)
    if query.document_type is not None:
        clauses["filter"].append({"term": {"document_type": query.document_type}})
    if query.encounter is not None:
        clauses["filter"].append({"term": {"encounters": str(query.encounter)}})
    return clauses


def versions_filter(withdrawal: Withdrawal, *, recorded_later: bool) -> Json:
    """Versions of the document that are still open at the withdrawal, or recorded after it."""
    at = _micros(withdrawal.at)
    clauses: Json = {
        "filter": [
            {"term": {"tenant_id": withdrawal.tenant_id}},
            {"term": {"patient_id": withdrawal.patient_id}},
            # The slash ends the ID, so "doc.1" never reaches "doc.10".
            {"prefix": {"reference": f"{withdrawal.document}/_history/"}},
            {"range": {"recorded_at": {"gt" if recorded_later else "lte": at}}},
        ],
    }
    if not recorded_later:
        clauses["must_not"] = [{"range": {"superseded_at": {"lte": at}}}]
    return {"bool": clauses}


def withdraw_script(withdrawal: Withdrawal) -> Json:
    """A fixed script. The moment is a parameter, never part of the code."""
    return {
        "lang": "painless",
        "source": "ctx._source.superseded_at = params.at",
        "params": {"at": _micros(withdrawal.at)},
    }


def to_document(chunk: EmbeddedChunk) -> Json:
    child, source = chunk.item.chunk, chunk.item.source
    document: Json = {
        "chunk_id": child.chunk_id,
        "parent_id": child.parent_id,
        "sibling_order": child.sibling_order,
        "text": child.text,
        "spans": [_span(span) for span in child.sources],
        "chunk_hash": child.chunk_hash,
        "splitter_version": child.splitter_version,
        "token_count": child.token_count,
        VECTOR: list(chunk.embedding.values),
    }
    match source:
        case PatientSource():
            document |= {
                "content_sha256": source.pointer.content_sha256,
                "tenant_id": source.tenant_id,
                "patient_id": source.patient_id,
                "reference": str(source.pointer.reference),
                "source_system": source.pointer.source_system,
                "document_type": source.document_type,
                "encounters": sorted(map(str, source.encounters)),
                "recorded_at": _micros(source.pointer.recorded_at),
                "effective_at": _optional_micros(source.pointer.effective_at),
                "superseded_at": _optional_micros(source.superseded_at),
            }
        case PolicySource():
            document |= {
                "content_sha256": source.content_sha256,
                "policy_id": source.policy_id,
                "revision": source.revision,
                "section": source.section,
                "effective_from": _optional_micros(source.effective_from),
                "effective_to": _optional_micros(source.effective_to),
            }
        case _:
            assert_never(source)
    return document


def from_document(document: Any, kind: IndexKind) -> IndexedChunk:
    """Rebuild the chunk through the domain checks. A malformed document is never repaired."""
    try:
        chunk = ChildChunk(
            chunk_id=document["chunk_id"],
            parent_id=document["parent_id"],
            sibling_order=document["sibling_order"],
            text=document["text"],
            sources=tuple(_read_span(span) for span in document["spans"]),
            chunk_hash=document["chunk_hash"],
            splitter_version=document["splitter_version"],
            token_count=document["token_count"],
        )
        return IndexedChunk(chunk, _read_source(document, kind))
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError, CareEvidenceError):
        raise UpstreamDataError from None


def _read_source(document: Json, kind: IndexKind) -> Source:
    if kind is IndexKind.POLICY:
        return PolicySource(
            policy_id=document["policy_id"],
            revision=document["revision"],
            section=document["section"],
            content_sha256=document["content_sha256"],
            effective_from=_optional_instant(document["effective_from"]),
            effective_to=_optional_instant(document["effective_to"]),
        )
    return PatientSource(
        tenant_id=document["tenant_id"],
        patient_id=document["patient_id"],
        pointer=SourcePointer(
            reference=FhirReference.parse(document["reference"]),
            source_system=document["source_system"],
            content_sha256=document["content_sha256"],
            recorded_at=_instant(document["recorded_at"]),
            effective_at=_optional_instant(document["effective_at"]),
        ),
        document_type=document["document_type"],
        superseded_at=_optional_instant(document["superseded_at"]),
        encounters=frozenset(map(FhirReference.parse, document["encounters"])),
    )


def _span(span: TextSpan | RowSpan) -> Json:
    if isinstance(span, TextSpan):
        return {"block": span.block_id, "start": span.start, "end": span.end}
    return {"block": span.block_id, "first_row": span.first_row, "last_row": span.last_row}


def _read_span(value: Json) -> TextSpan | RowSpan:
    if "start" in value:
        return TextSpan(value["block"], value["start"], value["end"])
    return RowSpan(value["block"], value["first_row"], value["last_row"])


def _micros(moment: datetime) -> int:
    return (moment - _EPOCH) // _MICROSECOND


def _optional_micros(moment: datetime | None) -> int | None:
    return None if moment is None else _micros(moment)


def _instant(micros: int) -> datetime:
    return _EPOCH + timedelta(microseconds=micros)


def _optional_instant(micros: int | None) -> datetime | None:
    return None if micros is None else _instant(micros)
