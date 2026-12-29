"""The OpenSearch adapter on the real engine. Run ``uv run poe search-up`` first.

It uses its own index names and removes only those at the end.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Sequence
from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import pytest

from careevidence.adapters.search.opensearch import (
    OpenSearchClient,
    OpenSearchIndex,
    OpenSearchLimits,
    OpenSearchRetriever,
    open_opensearch,
)
from careevidence.adapters.search.opensearch_documents import IndexKind
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.errors import UpstreamDataError, UpstreamUnavailableError
from careevidence.evaluation.contracts import Evidence, FhirLocation, RetrievedItem
from careevidence.evaluation.scorers.retrieval import (
    EvidenceNeed,
    RelevanceLabel,
    score_retrieval,
    target_of,
)
from careevidence.ingestion.corpus import load_corpus
from careevidence.retrieval.contracts import IndexedChunk, Leg, SearchQuery
from careevidence.retrieval.embeddings import InMemoryEmbeddingCache, VectorSpace, embed_chunks
from careevidence.retrieval.scope import PatientSearchScope, PatientSource, PolicySearchScope
from tests.contract.fhir_contract import FIXTURE_DIR
from tests.evaluation.builders import execution
from tests.retrieval.builders import HashEncoder, fixture_chunks, indexed, pointer
from tests.retrieval.retriever_contract import (
    NOW,
    QUERY,
    RetrieverContract,
    patient_scope,
    patient_world,
    policy_world,
)

pytestmark = pytest.mark.integration

URL = f"http://127.0.0.1:{os.environ.get('OPENSEARCH_PORT', '9200')}"
RUN = f"h3-test-{uuid4().hex[:12]}"
ENCODER = HashEncoder(dimension=32)


@pytest.fixture(scope="module")
def client() -> Iterator[OpenSearchClient]:
    with open_opensearch(URL) as opened:
        yield opened
        for name in opened.call("GET", f"/{RUN}*/_alias"):
            assert name.startswith(RUN)
            opened.call("DELETE", f"/{name}")


def fill(
    client: OpenSearchClient, name: str, kind: IndexKind, items: Sequence[IndexedChunk]
) -> str:
    index = OpenSearchIndex(client, f"{RUN}-{name}", kind, VectorSpace.of(ENCODER))
    index.create()
    index.add(embed_chunks(items, ENCODER, InMemoryEmbeddingCache()))
    index.refresh()
    return f"{RUN}-{name}"


@pytest.fixture(scope="module")
def h1_chunks() -> list[IndexedChunk]:
    return fixture_chunks(load_corpus(FIXTURE_DIR / "fhir"))


@pytest.fixture(scope="module")
def patients(client: OpenSearchClient) -> OpenSearchRetriever[PatientSearchScope]:
    name = fill(client, "patients", IndexKind.PATIENT, patient_world())
    return OpenSearchRetriever.open(client, name, IndexKind.PATIENT, ENCODER)


@pytest.fixture(scope="module")
def policies(client: OpenSearchClient) -> OpenSearchRetriever[PolicySearchScope]:
    name = fill(client, "policies", IndexKind.POLICY, policy_world())
    return OpenSearchRetriever.open(client, name, IndexKind.POLICY, ENCODER)


@pytest.fixture(scope="module")
def h1(
    client: OpenSearchClient, h1_chunks: list[IndexedChunk]
) -> OpenSearchRetriever[PatientSearchScope]:
    name = fill(client, "h1", IndexKind.PATIENT, h1_chunks)
    return OpenSearchRetriever.open(client, name, IndexKind.PATIENT, ENCODER)


class TestOpenSearchRetriever(RetrieverContract):
    pass


SCOPE = patient_scope("tenant_a", "patient_1")


def test_an_open_retriever_ignores_an_alias_switch(client: OpenSearchClient) -> None:
    world = patient_world()
    first = fill(client, "switch-1", IndexKind.PATIENT, world)
    second = fill(client, "switch-2", IndexKind.PATIENT, world[:1])
    alias = f"{RUN}-alias"

    def point_to(name: str) -> None:
        actions = [
            {"remove": {"index": f"{RUN}-switch-*", "alias": alias, "must_exist": False}},
            {"add": {"index": name, "alias": alias}},
        ]
        client.call("POST", "/_aliases", body={"actions": actions})

    client.call("PUT", f"/{first}/_alias/{alias}")
    pinned: OpenSearchRetriever[PatientSearchScope] = OpenSearchRetriever.open(
        client, alias, IndexKind.PATIENT, ENCODER
    )
    before = pinned.search(SCOPE, QUERY, Leg.LEXICAL, 100)
    point_to(second)
    after = pinned.search(SCOPE, QUERY, Leg.LEXICAL, 100)
    assert (after, after.index_version) == (before, first)
    reopened: OpenSearchRetriever[PatientSearchScope] = OpenSearchRetriever.open(
        client, alias, IndexKind.PATIENT, ENCODER
    )
    assert reopened.search(SCOPE, QUERY, Leg.LEXICAL, 100).index_version == second


def test_an_index_of_another_model_or_kind_cannot_be_opened(client: OpenSearchClient) -> None:
    name = fill(client, "checked", IndexKind.PATIENT, patient_world()[:1])
    for kind, encoder in (
        (IndexKind.POLICY, ENCODER),
        (IndexKind.PATIENT, HashEncoder("hash@2", dimension=32)),
        (IndexKind.PATIENT, HashEncoder(dimension=16)),
    ):
        with pytest.raises(UpstreamDataError):
            OpenSearchRetriever.open(client, name, kind, encoder)


def test_writing_twice_makes_no_copy_and_a_name_is_never_reused(client: OpenSearchClient) -> None:
    items = patient_world()
    name = fill(client, "twice", IndexKind.PATIENT, items)
    index = OpenSearchIndex(client, name, IndexKind.PATIENT, VectorSpace.of(ENCODER))
    index.add(embed_chunks(items, ENCODER, InMemoryEmbeddingCache()))
    index.refresh()
    assert client.call("GET", f"/{name}/_count")["count"] == len(items)
    with pytest.raises(UpstreamUnavailableError):
        index.create()


def test_a_missing_index_is_an_error_not_an_empty_result(client: OpenSearchClient) -> None:
    gone: OpenSearchRetriever[PatientSearchScope] = OpenSearchRetriever(
        client, f"{RUN}-gone", IndexKind.PATIENT, ENCODER
    )
    for leg in Leg:
        with pytest.raises(UpstreamUnavailableError):
            gone.search(SCOPE, QUERY, leg, 10)


def test_a_family_over_the_limit_is_refused(
    patients: OpenSearchRetriever[PatientSearchScope],
) -> None:
    with open_opensearch(URL, limits=OpenSearchLimits(max_hits=2)) as small:
        name = patients.search(SCOPE, QUERY, Leg.LEXICAL, 1).index_version
        short: OpenSearchRetriever[PatientSearchScope] = OpenSearchRetriever(
            small, name, IndexKind.PATIENT, ENCODER
        )
        with pytest.raises(UpstreamDataError):
            short.siblings(SCOPE, "tenant_a_patient_1_family")


def test_the_vector_graph_finds_almost_all_exact_neighbours(client: OpenSearchClient) -> None:
    """Approximate search must stay close to exact search when the graph is really used."""
    k = 50
    items = [
        indexed(
            f"near_{i}",
            PatientSource("tenant_a", "patient_1", pointer(f"near.{i}", 1, NOW, NOW), "letter"),
            f"synthetic passage {i}",
        )
        for i in range(3_000)
    ]
    hidden = [
        replace(item, source=replace(item.source, superseded_at=NOW + timedelta(seconds=1)))
        for item in items[::3]
        if isinstance(item.source, PatientSource)
    ]
    items[::3] = hidden
    name = fill(client, "graph", IndexKind.PATIENT, items)
    # By default the engine compares every vector when the filter leaves so few of them.
    client.call(
        "PUT",
        f"/{name}/_settings",
        body={"index.knn.advanced.filtered_exact_search_threshold": 0},
    )
    scope = patient_scope("tenant_a", "patient_1", NOW + timedelta(seconds=2))
    retriever: OpenSearchRetriever[PatientSearchScope] = OpenSearchRetriever.open(
        client, name, IndexKind.PATIENT, ENCODER
    )
    allowed = {i.chunk.chunk_id: i for n, i in enumerate(items) if n % 3}
    vectors = dict(
        zip(allowed, ENCODER.encode_passages([i.chunk.text for i in allowed.values()]), strict=True)
    )
    used = graph_requests(client)
    values = []
    for number in range(20):
        query = SearchQuery(f"question {number}")
        wanted = ENCODER.encode_query(query.text)
        exact = sorted(
            allowed, key=lambda c: -sum(a * b for a, b in zip(wanted, vectors[c], strict=True))
        )[:k]
        hits = retriever.search(scope, query, Leg.DENSE, k).hits
        needs = tuple(
            EvidenceNeed(c, (frozenset({target_of(evidence(allowed[c]))}),)) for c in exact
        )
        run = execution(
            case_id="ann",
            split=DatasetSplit.TRAIN,
            retrieved=tuple(
                RetrievedItem(
                    item_id=hit.item.chunk.chunk_id,
                    rank=rank,
                    score=hit.score,
                    evidence=(evidence(hit.item),),
                )
                for rank, hit in enumerate(hits, start=1)
            ),
        )
        recall = score_retrieval(run, RelevanceLabel("ann", DatasetSplit.TRAIN, needs), k=k)[0]
        assert recall.value is not None
        values.append(recall.value)
    assert graph_requests(client) > used
    mean = sum(values) / len(values)
    assert mean >= 0.95, f"recall against exact search is {mean:.4f}"


def graph_requests(client: OpenSearchClient) -> int:
    (node,) = client.call("GET", "/_plugins/_knn/stats/graph_query_requests")["nodes"].values()
    return int(node["graph_query_requests"])


def evidence(item: IndexedChunk) -> Evidence:
    source = item.source
    assert isinstance(source, PatientSource)
    reference = source.pointer.reference
    return Evidence(
        evidence_id=item.chunk.chunk_id,
        tenant_id=source.tenant_id,
        patient_id=source.patient_id,
        source_id=reference.resource_id,
        source_version=str(reference.version),
        source_sha256=source.pointer.content_sha256,
        location=FhirLocation(
            kind="fhir", reference=str(reference), json_pointer="/content/0/attachment/data"
        ),
    )
