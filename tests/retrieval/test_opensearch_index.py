"""What the OpenSearch index store sends and refuses, without an engine."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import httpx
import pytest

from careevidence.adapters.search.opensearch import OpenSearchLimits, open_opensearch
from careevidence.adapters.search.opensearch_documents import IndexKind, to_document
from careevidence.adapters.search.opensearch_index import OpenSearchIndexStore
from careevidence.domain.errors import (
    UpstreamDataError,
    UpstreamUnavailableError,
    ValidationError,
)
from careevidence.retrieval.embeddings import InMemoryEmbeddingCache, embed_chunks
from careevidence.retrieval.index_lifecycle import IndexManifest, Published, Withdrawal
from careevidence.retrieval.scope import PatientSearchScope
from tests.retrieval.lifecycle_contract import ENCODER, LETTER, WORLD
from tests.retrieval.retriever_contract import NOW

MICROS = 1_780_315_200_000_000  # NOW
WITHDRAWAL = Withdrawal("tenant_a", "patient_1", LETTER, NOW)

type Store = OpenSearchIndexStore[PatientSearchScope]


class Engine:
    """Answers each path with the next prepared body and keeps the requests."""

    def __init__(self, **answers: list[Any]) -> None:
        self._answers = answers
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        step = request.url.path.rsplit("/", 1)[-1].lstrip("_").replace("-", "_")
        return httpx.Response(200, json=self._answers[step].pop(0))

    def body(self, number: int = -1) -> dict[str, Any]:
        found: dict[str, Any] = json.loads(self.requests[number].content)
        return found


@contextmanager
def opened(
    engine: Engine, kind: IndexKind = IndexKind.PATIENT, max_hits: int = 2
) -> Iterator[Store]:
    limits = OpenSearchLimits(max_hits=max_hits)
    transport = httpx.MockTransport(engine)
    with open_opensearch("http://127.0.0.1:9200", limits=limits, transport=transport) as client:
        yield OpenSearchIndexStore(client, "chunks", kind, ENCODER)


def aliases(**names: list[str]) -> dict[str, Any]:
    return {
        f"chunks--{build}": {"aliases": {alias: {} for alias in found}}
        for build, found in names.items()
    }


def test_the_published_indexes_come_from_one_answer() -> None:
    answer = aliases(b1=[], b2=["chunks-previous"], b3=["chunks"])
    engine = Engine(alias=[answer, {}, answer])
    with opened(engine) as store:
        assert store.published() == Published("chunks--b3", "chunks--b2")
        assert store.published() == Published(None, None)
        assert store.names() == {"chunks--b1", "chunks--b2", "chunks--b3"}
    assert engine.requests[0].url.path == "/chunks--*/_alias"


@pytest.mark.parametrize(
    "answer",
    [
        aliases(b1=["chunks"], b2=["chunks"]),
        aliases(b1=["chunks-previous"], b2=["chunks-previous"]),
        {"chunks--b1": {}},
        {"chunks--b1": []},
    ],
)
def test_an_unclear_alias_is_an_error(answer: dict[str, Any]) -> None:
    with opened(Engine(alias=[answer])) as store, pytest.raises(UpstreamDataError):
        store.published()


def test_a_switch_is_one_request_that_checks_where_the_aliases_are() -> None:
    def remove(index: str, alias: str) -> dict[str, Any]:
        return {"remove": {"index": index, "alias": alias, "must_exist": True}}

    def add(index: str, alias: str) -> dict[str, Any]:
        return {"add": {"index": index, "alias": alias}}

    engine = Engine(aliases=[{"acknowledged": True}, {"acknowledged": True}, {}])
    with opened(engine) as store:
        store.switch(Published(None, None), Published("chunks--b1", None))
        assert engine.body() == {"actions": [add("chunks--b1", "chunks")]}
        before = Published("chunks--b2", "chunks--b1")
        store.switch(before, Published("chunks--b3", "chunks--b2"))
        assert engine.body() == {
            "actions": [
                remove("chunks--b2", "chunks"),
                remove("chunks--b1", "chunks-previous"),
                add("chunks--b3", "chunks"),
                add("chunks--b2", "chunks-previous"),
            ]
        }
        with pytest.raises(UpstreamUnavailableError):
            store.switch(before, Published("chunks--b1", None))


def page(*chunks: int, **change: Any) -> dict[str, Any]:
    embedded = embed_chunks([WORLD[i] for i in chunks], ENCODER, InMemoryEmbeddingCache())
    hits = [
        {"_index": "chunks--b1", "_source": to_document(c), "sort": [c.item.chunk.chunk_id]}
        for c in embedded
    ]
    return {"timed_out": False, "_shards": {"failed": 0}, "hits": {"hits": hits}} | change


def test_contents_are_read_page_by_page() -> None:
    engine = Engine(search=[page(0, 1), page(2, 3), page()])
    with opened(engine) as store:
        assert list(store.contents("chunks--b1")) == WORLD[:4]
    assert "search_after" not in engine.body(0)
    assert engine.body(2)["search_after"] == [WORLD[3].chunk.chunk_id]
    assert engine.body(0)["sort"] == [{"chunk_id": "asc"}]


def test_an_incomplete_page_is_an_error() -> None:
    no_sort = page(0, 1)
    del no_sort["hits"]["hits"][1]["sort"]
    for answer in (page(0, timed_out=True), page(0, _shards={"failed": 1})):
        with opened(Engine(search=[answer])) as store, pytest.raises(UpstreamUnavailableError):
            list(store.contents("chunks--b1"))
    with opened(Engine(search=[no_sort])) as store, pytest.raises(UpstreamDataError):
        list(store.contents("chunks--b1"))


DONE = {"updated": 1, "total": 1, "failures": [], "timed_out": False}


@pytest.mark.security
def test_a_withdrawal_reaches_only_the_open_versions_of_one_document() -> None:
    engine = Engine(count=[{"count": 0}], update_by_query=[DONE])
    with opened(engine) as store:
        assert store.withdraw("chunks--b1", WITHDRAWAL) == 1
    owner = [
        {"term": {"tenant_id": "tenant_a"}},
        {"term": {"patient_id": "patient_1"}},
        {"prefix": {"reference": "DocumentReference/doc.1/_history/"}},
    ]
    assert engine.body(0) == {
        "query": {"bool": {"filter": [*owner, {"range": {"recorded_at": {"gt": MICROS}}}]}}
    }
    assert engine.body(1) == {
        "query": {
            "bool": {
                "filter": [*owner, {"range": {"recorded_at": {"lte": MICROS}}}],
                "must_not": [{"range": {"superseded_at": {"lte": MICROS}}}],
            }
        },
        "script": {
            "lang": "painless",
            "source": "ctx._source.superseded_at = params.at",
            "params": {"at": MICROS},
        },
    }
    assert engine.requests[1].url.params["refresh"] == "true"


@pytest.mark.parametrize(
    "answers",
    [
        {"count": [{"count": 1}]},
        {"count": [{}]},
        {"count": [{"count": 0}], "update_by_query": [DONE | {"updated": 0}]},
        {"count": [{"count": 0}], "update_by_query": [DONE | {"failures": [{}]}]},
        {"count": [{"count": 0}], "update_by_query": [DONE | {"timed_out": True}]},
        {"count": [{"count": 0}], "update_by_query": [{"failures": [], "timed_out": False}]},
    ],
)
def test_a_withdrawal_that_is_not_complete_is_an_error(answers: dict[str, list[Any]]) -> None:
    with opened(Engine(**answers)) as store, pytest.raises(UpstreamDataError):
        store.withdraw("chunks--b1", WITHDRAWAL)


def test_policies_have_no_withdrawal() -> None:
    engine = Engine()
    with opened(engine, IndexKind.POLICY) as store, pytest.raises(ValidationError):
        store.withdraw("chunks--b1", WITHDRAWAL)
    assert engine.requests == []


def test_the_manifest_is_kept_in_the_index() -> None:
    engine = Engine(chunks__b1=[{}])
    manifest = IndexManifest.of(WORLD)
    with opened(engine) as store:
        assert store.create("b1", manifest) == "chunks--b1"
    build = engine.body()["mappings"]["_meta"]["build"]
    assert build["content_sha256"] == manifest.content_sha256
    assert (build["chunk_count"], build["splitter_versions"]) == (len(WORLD), ["test"])


@pytest.mark.security
def test_a_store_never_touches_the_indexes_of_another_alias() -> None:
    engine = Engine()
    with opened(engine) as store:
        calls: list[Callable[[str], object]] = [
            store.drop,
            store.refresh,
            store.reader,
            lambda name: list(store.contents(name)),
            lambda name: store.add(name, ()),
            lambda name: store.withdraw(name, WITHDRAWAL),
            lambda name: store.switch(Published(None, None), Published(name, None)),
            lambda name: store.switch(Published(name, None), Published(None, None)),
        ]
        for name in ("chunks", "chunks--*", "chunks--", "other--b1", "chunks-old--b1", "_all"):
            for call in calls:
                with pytest.raises(ValidationError):
                    call(name)
        for build_id in ("", "*", "a-b", "A", "a" * 41):
            with pytest.raises(ValidationError):
                store.create(build_id, IndexManifest.of(WORLD))
    assert engine.requests == []


@pytest.mark.parametrize("alias", ["", "a--b", "-a", "a-", "A", "a*", "x-previous", "a" * 41])
def test_unsafe_aliases_are_refused(alias: str) -> None:
    transport = httpx.MockTransport(Engine())
    with (
        open_opensearch("http://127.0.0.1:9200", transport=transport) as client,
        pytest.raises(ValidationError),
    ):
        OpenSearchIndexStore(client, alias, IndexKind.PATIENT, ENCODER)
