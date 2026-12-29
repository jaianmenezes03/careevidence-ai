"""OpenSearch behind the retrieval ports: scoped BM25 and vector search (ADR-028)."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import batched
from math import isfinite
from typing import assert_never

import httpx

from careevidence.adapters.fhir.hapi import is_loopback
from careevidence.adapters.search.opensearch_documents import (
    VECTOR,
    IndexKind,
    Json,
    from_document,
    index_body,
    index_meta,
    scope_filter,
    search_filter,
    to_document,
)
from careevidence.domain.errors import UpstreamDataError, UpstreamUnavailableError
from careevidence.domain.validation import require
from careevidence.retrieval.contracts import Hit, IndexedChunk, Leg, LegResult, SearchQuery
from careevidence.retrieval.embeddings import EmbeddedChunk, VectorSpace, require_space
from careevidence.retrieval.ports import EncoderPort
from careevidence.retrieval.scope import PatientSearchScope, PolicySearchScope, SearchScope
from careevidence.telemetry.logging import silence_http_client_logs

_BACKEND = "opensearch"
# Also keeps wildcards, lists of indexes and path parts out of the URL.
_INDEX_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,99}")
_ORDER: list[Json] = [{"_score": "desc"}, {"chunk_id": "asc"}]


@dataclass(frozen=True, slots=True)
class OpenSearchLimits:
    request_seconds: float = 5.0
    bulk_seconds: float = 60.0
    bulk_size: int = 250
    max_hits: int = 500  # also the most chunks one parent can have


class OpenSearchClient:
    """JSON calls with a time limit. Errors carry no address, query or engine message.

    There is no retry: the caller knows better if the time it has left is enough.
    """

    def __init__(self, client: httpx.Client, limits: OpenSearchLimits) -> None:
        self._client = client
        self.limits = limits

    def call(
        self,
        method: str,
        path: str,
        *,
        body: Json | None = None,
        lines: Sequence[Json] | None = None,
        seconds: float | None = None,
    ) -> Json:
        content = None
        if lines is not None:
            content = "".join(json.dumps(line) + "\n" for line in lines)
        elif body is not None:
            content = json.dumps(body)
        kind = "application/x-ndjson" if lines is not None else "application/json"
        try:
            response = self._client.request(
                method,
                path,
                content=content,
                headers={"Content-Type": kind},
                timeout=seconds or self.limits.request_seconds,
            )
        except httpx.HTTPError:
            raise UpstreamUnavailableError from None
        if response.status_code not in {200, 201}:
            raise UpstreamUnavailableError
        try:
            payload = response.json()
        except (ValueError, RecursionError):
            raise UpstreamDataError from None
        if not isinstance(payload, dict):
            raise UpstreamDataError
        return payload

    def search(self, index: str, body: Json) -> list[Json]:
        """Hits of a complete answer. A partial one is a failure, never a short result."""
        limits: Json = {
            "track_total_hits": False,
            "timeout": f"{int(self.limits.request_seconds * 1000)}ms",
        }
        path = f"/{index}/_search?allow_partial_search_results=false"
        answer = self.call("POST", path, body=body | limits)
        try:
            if answer["timed_out"] is not False or answer["_shards"]["failed"] != 0:
                raise UpstreamUnavailableError
            hits = answer["hits"]["hits"]
            if len(hits) > body["size"] or any(hit["_index"] != index for hit in hits):
                raise UpstreamDataError
        except (KeyError, TypeError):
            raise UpstreamDataError from None
        return list(hits)


class OpenSearchIndex:
    """Creates and fills one physical index. Publishing it is a separate step (H3 T6)."""

    def __init__(
        self, client: OpenSearchClient, name: str, kind: IndexKind, space: VectorSpace
    ) -> None:
        self._client = client
        self._name = _index_name(name)
        self._kind = kind
        self._space = space

    def create(self, build: Json | None = None) -> None:
        """Fail if the name exists. ``build`` records what the index is made from."""
        body = index_body(self._kind, self._space, build)
        self._client.call("PUT", f"/{self._name}", body=body)

    def add(self, chunks: Sequence[EmbeddedChunk]) -> None:
        """Write the chunks. Repeating it writes the same documents again, not copies."""
        require_space(self._space, chunks)
        require(
            all(IndexKind.of_source(chunk.item.source) is self._kind for chunk in chunks),
            "Patient records and policies never share an index.",
        )
        limits = self._client.limits
        for batch in batched(chunks, limits.bulk_size):
            lines: list[Json] = []
            for chunk in batch:
                lines += [{"index": {"_id": chunk.item.chunk.chunk_id}}, to_document(chunk)]
            path = f"/{self._name}/_bulk?require_alias=false"
            answer = self._client.call("POST", path, lines=lines, seconds=limits.bulk_seconds)
            if answer.get("errors") is not False or len(answer.get("items", ())) != len(batch):
                raise UpstreamDataError("The search engine refused some chunks.")

    def refresh(self) -> None:
        """Make what was written visible to searches."""
        self._client.call(
            "POST", f"/{self._name}/_refresh", seconds=self._client.limits.bulk_seconds
        )


class OpenSearchRetriever[S: (PatientSearchScope, PolicySearchScope)]:
    """Reads one physical index, so a later alias switch cannot mix two versions.

    It implements ``RetrieverPort`` and ``SiblingPort``. Build it with :meth:`open`.
    """

    def __init__(
        self, client: OpenSearchClient, index: str, kind: IndexKind, encoder: EncoderPort
    ) -> None:
        self._client = client
        self._index = _index_name(index)
        self._kind = kind
        self._encoder = encoder

    @classmethod
    def open(
        cls, client: OpenSearchClient, name: str, kind: IndexKind, encoder: EncoderPort
    ) -> OpenSearchRetriever[S]:
        """Resolve an alias or a name to its physical index and check what it holds."""
        answer = client.call("GET", f"/{_index_name(name)}/_mapping")
        if len(answer) != 1:
            raise UpstreamDataError
        ((index, content),) = answer.items()
        try:
            meta = content["mappings"]["_meta"]
            wanted = index_meta(kind, VectorSpace.of(encoder))
            fits = all(meta[name] == value for name, value in wanted.items())
        except (KeyError, TypeError):
            raise UpstreamDataError from None
        if not fits:
            raise UpstreamDataError("The index was made for another schema, source or model.")
        return cls(client, index, kind, encoder)

    def search(self, scope: S, query: SearchQuery, leg: Leg, limit: int) -> LegResult:
        self._require_kind(scope)
        require(1 <= limit <= self._client.limits.max_hits, "Search limit is out of range.")
        only = {"bool": search_filter(scope, query)}
        match leg:
            case Leg.LEXICAL:
                # "match" reads the text as words. It has no operators or wildcards.
                words = {"match": {"text": {"query": query.text}}}
                ranked: Json = {"bool": {"must": [words], "filter": [only]}}
            case Leg.DENSE:
                vector = list(self._encoder.encode_query(query.text))
                ranked = {"knn": {VECTOR: {"vector": vector, "k": limit, "filter": only}}}
            case _:
                assert_never(leg)
        hits = tuple(
            Hit(self._item(hit), _score(hit))
            for hit in self._hits({"query": ranked, "size": limit, "sort": _ORDER})
        )
        return LegResult(scope, query, leg, _BACKEND, self._index, hits)

    def siblings(self, scope: SearchScope, parent_id: str) -> Sequence[IndexedChunk]:
        self._require_kind(scope)
        clauses = scope_filter(scope)
        clauses["filter"].append({"term": {"parent_id": parent_id}})
        size = self._client.limits.max_hits
        body: Json = {
            "query": {"bool": clauses},
            "size": size + 1,
            "sort": [{"sibling_order": "asc"}, {"chunk_id": "asc"}],
        }
        found = [self._item(hit) for hit in self._hits(body)]
        if len(found) > size:  # a family cut short would look complete
            raise UpstreamDataError
        return found

    def _require_kind(self, scope: SearchScope) -> None:
        require(IndexKind.of_scope(scope) is self._kind, "This index holds another kind of source.")

    def _hits(self, body: Json) -> list[Json]:
        shown: Json = {"_source": {"excludes": [VECTOR]}, "track_scores": True}
        return self._client.search(self._index, body | shown)

    def _item(self, hit: Json) -> IndexedChunk:
        return from_document(hit.get("_source"), self._kind)


def _score(hit: Json) -> float:
    score = hit.get("_score")
    if not isinstance(score, int | float) or not isfinite(score):
        raise UpstreamDataError
    return float(score)


def _index_name(name: str) -> str:
    require(_INDEX_NAME.fullmatch(name) is not None, "Invalid index name.")
    return name


@contextmanager
def open_opensearch(
    base_url: str,
    *,
    limits: OpenSearchLimits | None = None,
    transport: httpx.BaseTransport | None = None,
) -> Iterator[OpenSearchClient]:
    """Open a client and close its connections at the end. Errors never echo the address."""
    try:
        url = httpx.URL(base_url.rstrip("/"))
    except httpx.InvalidURL:
        raise ValueError("Invalid search engine URL.") from None
    if not url.host or url.userinfo or url.query or url.fragment:
        raise ValueError("The search engine URL must be absolute, without credentials or query.")
    if url.scheme != "https" and not (url.scheme == "http" and is_loopback(url.host)):
        raise ValueError("The search engine URL must use HTTPS outside this machine.")
    silence_http_client_logs()
    # Proxy settings of the machine must not send patient text through another host.
    with httpx.Client(base_url=url, transport=transport, trust_env=False) as client:
        yield OpenSearchClient(client, limits or OpenSearchLimits())
