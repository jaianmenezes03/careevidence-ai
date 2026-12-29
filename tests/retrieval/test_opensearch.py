"""The OpenSearch adapter without an engine: what it sends, and which answers it refuses.

The answers were recorded from OpenSearch 2.19.9. ``test_opensearch_live.py`` uses the engine.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from careevidence.adapters.search.opensearch import (
    OpenSearchIndex,
    OpenSearchLimits,
    OpenSearchRetriever,
    open_opensearch,
)
from careevidence.adapters.search.opensearch_documents import (
    IndexKind,
    from_document,
    to_document,
)
from careevidence.domain.errors import (
    UpstreamDataError,
    UpstreamUnavailableError,
    ValidationError,
)
from careevidence.retrieval.contracts import IndexedChunk, Leg
from careevidence.retrieval.embeddings import (
    EmbeddedChunk,
    InMemoryEmbeddingCache,
    VectorSpace,
    embed_chunks,
)
from careevidence.retrieval.scope import PatientSearchScope, PatientSource, PolicySearchScope
from tests.retrieval.builders import HashEncoder
from tests.retrieval.retriever_contract import (
    NOW,
    QUERY,
    VISIT,
    patient_scope,
    patient_world,
    policy_world,
)

RECORDED: dict[str, Any] = json.loads(
    (Path(__file__).parent / "recorded" / "opensearch_2_19_9.json").read_text(encoding="utf-8")
)
NAME = "h3-recorded-patients"
SEARCH, MAPPING, BULK = f"POST /{NAME}/_search", f"GET /{NAME}/_mapping", f"POST /{NAME}/_bulk"
ENCODER = HashEncoder(dimension=32)
SPACE = VectorSpace.of(ENCODER)
SCOPE = patient_scope("tenant_a", "patient_1")
FAMILY = [i for i in patient_world() if i.chunk.chunk_id.startswith("tenant_a_patient_1_part")]
MICROS = 1_780_315_200_000_000  # NOW

type Retriever = OpenSearchRetriever[PatientSearchScope]


class Replay:
    """Gives the recorded answers and keeps every request."""

    def __init__(self, change: Callable[[dict[str, Any]], None] | None = None) -> None:
        self.answers = deepcopy(RECORDED)
        if change is not None:
            change(self.answers)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(200, json=self.answers[f"{request.method} {request.url.path}"])

    @property
    def body(self) -> dict[str, Any]:
        found: dict[str, Any] = json.loads(self.requests[-1].content)
        return found


@contextmanager
def opened(
    handler: Callable[[httpx.Request], httpx.Response], limits: OpenSearchLimits | None = None
) -> Iterator[Retriever]:
    transport = httpx.MockTransport(handler)
    with open_opensearch("http://127.0.0.1:9200", limits=limits, transport=transport) as client:
        yield OpenSearchRetriever(client, NAME, IndexKind.PATIENT, ENCODER)


def embedded(items: list[IndexedChunk]) -> tuple[EmbeddedChunk, ...]:
    return embed_chunks(items, ENCODER, InMemoryEmbeddingCache())


def test_a_recorded_answer_becomes_the_same_chunks() -> None:
    with opened(Replay()) as retriever:
        result = retriever.search(SCOPE, QUERY, Leg.LEXICAL, 10)
        assert [hit.item for hit in result.hits] == FAMILY
        assert (result.backend, result.index_version) == ("opensearch", NAME)
        assert list(retriever.siblings(SCOPE, "tenant_a_patient_1_family")) == FAMILY


SCOPE_FILTER = {
    "filter": [
        {"term": {"tenant_id": "tenant_a"}},
        {"term": {"patient_id": "patient_1"}},
        {"range": {"recorded_at": {"lte": MICROS}}},
        {"term": {"document_type": "letter"}},
        {"term": {"encounters": str(VISIT)}},
    ],
    "must_not": [
        {"range": {"superseded_at": {"lte": MICROS}}},
        {"range": {"effective_at": {"gt": MICROS}}},
    ],
}


@pytest.mark.security
def test_both_legs_filter_inside_the_engine() -> None:
    query = replace(QUERY, document_type="letter", encounter=VISIT)
    replay = Replay(lambda answers: answers[SEARCH]["hits"].update(hits=[]))
    with opened(replay) as retriever:
        retriever.search(SCOPE, query, Leg.LEXICAL, 10)
        words = {"match": {"text": {"query": "signed referral"}}}
        assert replay.body["query"] == {
            "bool": {"must": [words], "filter": [{"bool": SCOPE_FILTER}]}
        }
        retriever.search(SCOPE, query, Leg.DENSE, 10)
        assert replay.body["query"] == {
            "knn": {
                "vector": {
                    "vector": list(ENCODER.encode_query("signed referral")),
                    "k": 10,
                    "filter": {"bool": SCOPE_FILTER},
                }
            }
        }
    request = replay.requests[-1]
    assert request.url.params["allow_partial_search_results"] == "false"
    assert (replay.body["size"], replay.body["timeout"]) == (10, "5000ms")
    assert replay.body["_source"] == {"excludes": ["vector"]}


def first(answers: dict[str, Any]) -> dict[str, Any]:
    hit: dict[str, Any] = answers[SEARCH]["hits"]["hits"][0]
    return hit


@pytest.mark.security
@pytest.mark.parametrize(
    ("change", "error"),
    [
        (lambda a: a[SEARCH].update(timed_out=True), UpstreamUnavailableError),
        (lambda a: a[SEARCH]["_shards"].update(failed=1), UpstreamUnavailableError),
        (lambda a: a[SEARCH].pop("_shards"), UpstreamDataError),
        (lambda a: a[SEARCH].pop("hits"), UpstreamDataError),
        (lambda a: a.update({SEARCH: []}), UpstreamDataError),
        (lambda a: first(a).update(_index="other"), UpstreamDataError),
        (lambda a: first(a).update(_score=None), UpstreamDataError),
        (lambda a: first(a).pop("_source"), UpstreamDataError),
        (lambda a: first(a)["_source"].pop("reference"), UpstreamDataError),
        (lambda a: first(a)["_source"].update(token_count=0), UpstreamDataError),
        (lambda a: first(a)["_source"].update(recorded_at="now"), UpstreamDataError),
        (lambda a: first(a)["_source"].update(recorded_at=10**30), UpstreamDataError),
        (lambda a: first(a)["_source"].update(patient_id="patient_2"), UpstreamDataError),
        (lambda a: first(a)["_source"].update(tenant_id="tenant_b"), UpstreamDataError),
        (lambda a: first(a)["_source"].update(superseded_at=MICROS), UpstreamDataError),
    ],
)
def test_a_partial_or_wrong_answer_is_never_a_result(
    change: Callable[[dict[str, Any]], None], error: type[Exception]
) -> None:
    with opened(Replay(change)) as retriever, pytest.raises(error):
        retriever.search(SCOPE, QUERY, Leg.LEXICAL, 10)


def test_an_infinite_score_is_refused() -> None:
    text = json.dumps(RECORDED[SEARCH]).replace('"_score": 0.26706278', '"_score": 1e999')
    with (
        opened(lambda _: httpx.Response(200, text=text)) as retriever,
        pytest.raises(UpstreamDataError),
    ):
        retriever.search(SCOPE, QUERY, Leg.LEXICAL, 10)


def test_an_answer_over_the_limit_is_refused() -> None:
    with opened(Replay()) as retriever, pytest.raises(UpstreamDataError):
        retriever.search(SCOPE, QUERY, Leg.LEXICAL, 2)
    with opened(Replay(), OpenSearchLimits(max_hits=2)) as retriever:
        with pytest.raises(UpstreamDataError):
            retriever.siblings(SCOPE, "tenant_a_patient_1_family")
        for limit in (0, 3):
            with pytest.raises(ValidationError):
                retriever.search(SCOPE, QUERY, Leg.LEXICAL, limit)


@pytest.mark.security
def test_an_engine_failure_is_an_error_without_details() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot reach {request.url}")

    answers: list[Callable[[httpx.Request], httpx.Response]] = [
        refuse,
        lambda _: httpx.Response(500, json={"error": "secret text"}),
        lambda _: httpx.Response(404, json={"error": "secret text"}),
        lambda _: httpx.Response(302, headers={"Location": "http://example.test"}),
    ]
    for answer in answers:
        with opened(answer) as retriever, pytest.raises(UpstreamUnavailableError) as caught:
            retriever.search(SCOPE, QUERY, Leg.LEXICAL, 10)
        assert str(caught.value) == "The data source is unavailable."
        assert caught.value.__cause__ is None
        assert caught.value.__context__ is None or caught.value.__suppress_context__
    with (
        opened(lambda _: httpx.Response(200, text="<html>")) as retriever,
        pytest.raises(UpstreamDataError),
    ):
        retriever.search(SCOPE, QUERY, Leg.LEXICAL, 10)


def test_opening_an_index_checks_what_it_holds() -> None:
    def meta(**change: object) -> Callable[[dict[str, Any]], None]:
        return lambda answers: answers[MAPPING][NAME]["mappings"]["_meta"].update(change)

    def try_open(replay: Replay) -> Retriever:
        transport = httpx.MockTransport(replay)
        with open_opensearch("http://127.0.0.1:9200", transport=transport) as client:
            return OpenSearchRetriever.open(client, NAME, IndexKind.PATIENT, ENCODER)

    try_open(Replay())
    changes: list[Callable[[dict[str, Any]], None]] = [
        meta(schema_version=2),
        meta(kind="policy"),
        meta(model_id="hash@2"),
        meta(dimension=16),
        lambda answers: answers[MAPPING][NAME]["mappings"].pop("_meta"),
        lambda answers: answers[MAPPING].update(second=answers[MAPPING][NAME]),
        lambda answers: answers[MAPPING].clear(),
        lambda answers: answers.update({MAPPING: [NAME]}),
    ]
    for change in changes:
        with pytest.raises(UpstreamDataError):
            try_open(Replay(change))


def test_a_scope_of_the_other_kind_is_refused_before_any_call() -> None:
    replay = Replay()
    policy = PolicySearchScope("policy_1", "r2", NOW)
    transport = httpx.MockTransport(replay)
    with open_opensearch("http://127.0.0.1:9200", transport=transport) as client:
        wrong: OpenSearchRetriever[PolicySearchScope] = OpenSearchRetriever(
            client, NAME, IndexKind.PATIENT, ENCODER
        )
        with pytest.raises(ValidationError):
            wrong.search(policy, QUERY, Leg.LEXICAL, 10)
        with pytest.raises(ValidationError):
            wrong.siblings(policy, "parent_1")
    assert replay.requests == []


def test_every_document_survives_a_round_trip_through_json() -> None:
    odd = patient_world()[0]
    assert isinstance(odd.source, PatientSource)
    moved = replace(odd, source=replace(odd.source, superseded_at=NOW + timedelta(microseconds=7)))
    for item in [*patient_world(), moved, *policy_world()]:
        (chunk,) = embedded([item])
        document = json.loads(json.dumps(to_document(chunk)))
        assert from_document(document, IndexKind.of_source(item.source)) == item


def test_chunks_are_written_in_batches_under_their_own_id() -> None:
    replay = Replay()
    replay.answers[BULK]["items"] = [{}]
    transport, limits = httpx.MockTransport(replay), OpenSearchLimits(bulk_size=1)
    with open_opensearch("http://127.0.0.1:9200", limits=limits, transport=transport) as client:
        index = OpenSearchIndex(client, NAME, IndexKind.PATIENT, SPACE)
        index.add(embedded(FAMILY))
        assert len(replay.requests) == 3
        action, document = map(json.loads, replay.requests[0].content.splitlines())
        assert action == {"index": {"_id": FAMILY[0].chunk.chunk_id}}
        assert document == to_document(embedded(FAMILY)[0])

        replay.answers[BULK]["errors"] = True
        with pytest.raises(UpstreamDataError):
            index.add(embedded(FAMILY[:1]))
        replay.answers[BULK] |= {"errors": False, "items": []}
        with pytest.raises(UpstreamDataError):
            index.add(embedded(FAMILY[:1]))


@pytest.mark.security
def test_foreign_vectors_and_mixed_sources_are_never_written() -> None:
    replay = Replay()
    transport = httpx.MockTransport(replay)
    with open_opensearch("http://127.0.0.1:9200", transport=transport) as client:
        other = VectorSpace("hash@2", 32)
        for index, items in (
            (OpenSearchIndex(client, NAME, IndexKind.PATIENT, other), FAMILY),
            (OpenSearchIndex(client, NAME, IndexKind.PATIENT, SPACE), policy_world()),
            (OpenSearchIndex(client, NAME, IndexKind.POLICY, SPACE), FAMILY),
        ):
            with pytest.raises(ValidationError):
                index.add(embedded(items))
    assert replay.requests == []


@pytest.mark.security
@pytest.mark.parametrize(
    "url",
    [
        "http://search.example.test:9200",
        "https://user:pass@search.example.test",
        "https://search.example.test?x=1",
        "https://search.example.test#x",
        "ftp://127.0.0.1",
        "127.0.0.1",
        "http://[",
    ],
)
def test_unsafe_addresses_are_refused_without_echo(url: str) -> None:
    with pytest.raises(ValueError, match="URL") as caught, open_opensearch(url):
        pass
    assert "example" not in str(caught.value)


@pytest.mark.security
@pytest.mark.parametrize("name", ["", "*", "a,b", "_all", "../x", "a/b", "A", "a" * 101])
def test_unsafe_index_names_are_refused(name: str) -> None:
    transport = httpx.MockTransport(Replay())
    with open_opensearch("http://127.0.0.1:9200", transport=transport) as client:
        with pytest.raises(ValidationError):
            OpenSearchIndex(client, name, IndexKind.PATIENT, SPACE)
        with pytest.raises(ValidationError):
            OpenSearchRetriever(client, name, IndexKind.PATIENT, ENCODER)
        with pytest.raises(ValidationError):
            OpenSearchRetriever.open(client, name, IndexKind.PATIENT, ENCODER)
