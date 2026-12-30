"""The whole retrieval path with an exact in-memory engine and a fake reranker."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from careevidence.domain.errors import (
    UpstreamDataError,
    UpstreamUnavailableError,
    ValidationError,
)
from careevidence.domain.fhir import FhirScope
from careevidence.ingestion.corpus import load_corpus
from careevidence.retrieval.context import ContextConfig
from careevidence.retrieval.contracts import Hit, IndexedChunk, Leg, LegResult, SearchQuery
from careevidence.retrieval.fusion import fuse
from careevidence.retrieval.ports import RerankerPort, RerankerTimeoutError, RetrieverPort
from careevidence.retrieval.rerank import DegradationReason
from careevidence.retrieval.scope import (
    PatientSearchScope,
    PatientSource,
    PolicySearchScope,
    PolicySource,
    SearchScope,
)
from careevidence.retrieval.service import (
    RetrievalConfig,
    RetrievalResult,
    RetrievalService,
    SubQueryOutcome,
)
from tests.contract.fhir_contract import FIXTURE_DIR, scope_for
from tests.retrieval.builders import ExactRetriever, fixture_chunks, indexed, pointer, sha

NOW = datetime(2026, 6, 1, tzinfo=UTC)
PATIENT = FhirScope("actor", "tenant_a", "patient_1")
SCOPE = PatientSearchScope(PATIENT, NOW)
SOURCE = PatientSource("tenant_a", "patient_1", pointer("doc.1", 1, NOW, NOW), "letter")
REFERRAL, IMAGING = SearchQuery("referral"), SearchQuery("imaging")


class Scripted:
    """Answers each query with fixed chunks, in both legs, and keeps every call."""

    def __init__(self, answers: dict[str, list[IndexedChunk]], **change: Any) -> None:
        self._answers = answers
        self._change = change
        self.calls: list[tuple[str, Leg, int]] = []

    def search(self, scope: SearchScope, query: SearchQuery, leg: Leg, limit: int) -> LegResult:
        self.calls.append((query.text, leg, limit))
        hits = tuple(Hit(c, float(-i)) for i, c in enumerate(self._answers.get(query.text, [])))
        return replace(LegResult(scope, query, leg, "test", "index_1", hits), **self._change)


class NoSiblings:
    def siblings(self, scope: SearchScope, parent_id: str) -> Sequence[IndexedChunk]:
        raise UpstreamUnavailableError


class FakeReranker:
    model_id = "fake@1"
    timeout_seconds = 1.0

    def __init__(self, answer: Callable[[Sequence[str]], tuple[float, ...]]) -> None:
        self._answer = answer
        self.calls: list[tuple[str, tuple[str, ...]]] = []

    def score(self, query: str, passages: Sequence[str]) -> tuple[float, ...]:
        self.calls.append((query, tuple(passages)))
        return self._answer(passages)


def chunks(*names: str) -> list[IndexedChunk]:
    return [indexed(n, SOURCE, f"passage {n}") for n in names]


def last_first(passages: Sequence[str]) -> tuple[float, ...]:
    return tuple(float(i) for i in range(len(passages)))


def ask(service: RetrievalService[PatientSearchScope], **queries: SearchQuery) -> RetrievalResult:
    return service.retrieve(SCOPE, "the question", queries, patient=PATIENT)


def ranking(result: RetrievalResult) -> list[str]:
    return [c.pooled.item.chunk.chunk_id for c in result.ranking]


def packed(result: RetrievalResult) -> list[str]:
    return [p.item.chunk.chunk_id for p in result.context.passages]


def build(
    engine: RetrieverPort[PatientSearchScope],
    *,
    reranker: RerankerPort | None = None,
    config: RetrievalConfig | None = None,
) -> RetrievalService[PatientSearchScope]:
    return RetrievalService(engine, NoSiblings(), reranker=reranker, config=config)


def test_every_sub_query_is_searched_on_every_leg_with_the_configured_limit() -> None:
    engine = Scripted({"referral": chunks("a", "b"), "imaging": chunks("x")})
    result = ask(
        build(engine, config=RetrievalConfig(leg_limit=7)),
        first=REFERRAL,
        second=IMAGING,
    )
    assert sorted(engine.calls) == sorted(
        (q, leg, 7) for q in ("referral", "imaging") for leg in Leg
    )
    assert ranking(result) == packed(result) == ["a", "x", "b"]
    assert (result.backend, result.index_version) == ("test", "index_1")
    assert (result.reranker_id, result.degradation) == (None, None)
    assert [c.score for c in result.ranking] == [None, None, None]


def test_the_reranker_sees_the_whole_pool_once_before_the_cut() -> None:
    engine = Scripted({"referral": chunks("a", "b", "c"), "imaging": chunks("x")})
    model = FakeReranker(last_first)
    config = RetrievalConfig(context=ContextConfig(max_chunks=1))
    service = build(engine, reranker=model, config=config)
    result = ask(service, first=REFERRAL, second=IMAGING)
    pool = ("passage a", "passage x", "passage b", "passage c")
    assert model.calls == [("the question", pool)]
    assert ranking(result) == ["c", "b", "x", "a"]
    assert packed(result) == ["c"]
    assert result.reranker_id == "fake@1"
    assert result.outcomes == {
        "first": SubQueryOutcome.IN_CONTEXT,
        "second": SubQueryOutcome.LEFT_OUT,
    }


def test_a_failed_reranker_gives_the_result_of_no_reranker_and_says_so() -> None:
    def late(_: Sequence[str]) -> tuple[float, ...]:
        raise RerankerTimeoutError

    engine = Scripted({"referral": chunks("a", "b", "c")})
    plain = ask(build(engine), only=REFERRAL)
    degraded = ask(build(engine, reranker=FakeReranker(late)), only=REFERRAL)
    assert degraded.context == plain.context
    assert degraded.ranking == plain.ranking
    assert degraded.degradation is not None
    assert degraded.degradation.reason is DegradationReason.TIMEOUT


def test_missing_evidence_stays_missing() -> None:
    engine = Scripted({"referral": chunks("a")})
    service = build(engine)
    partial = ask(service, first=REFERRAL, second=IMAGING)
    assert partial.outcomes["second"] is SubQueryOutcome.NOTHING_FOUND
    assert packed(partial) == ["a"]
    empty = ask(service, second=IMAGING)
    assert empty.context.no_evidence
    assert (empty.ranking, empty.index_version) == ((), "index_1")


def test_the_pool_limit_applies_before_the_reranker() -> None:
    engine = Scripted({"referral": chunks("a", "b", "c")})
    model = FakeReranker(last_first)
    config = RetrievalConfig(pool_limit=2)
    ask(build(engine, reranker=model, config=config), only=REFERRAL)
    assert model.calls[0][1] == ("passage a", "passage b")


def test_the_rank_constant_reaches_the_fusion() -> None:
    engine = Scripted({"referral": chunks("a")})
    config = RetrievalConfig(rank_constant=1, legs=(Leg.LEXICAL,))
    result = ask(build(engine, config=config), only=REFERRAL)
    assert result.ranking[0].pooled.found_by[0].candidate.fused_score == 0.5


OTHER_SCOPE = PatientSearchScope(FhirScope("actor", "tenant_a", "patient_2"), NOW)


@pytest.mark.security
@pytest.mark.parametrize(
    "change",
    [
        {"scope": OTHER_SCOPE, "hits": ()},
        {"scope": replace(SCOPE, as_of=datetime(2026, 7, 1, tzinfo=UTC))},
        {"query": SearchQuery("something else")},
        {"leg": Leg.DENSE},
        {"hits": tuple(Hit(c, 1.0) for c in chunks("a", "b", "c"))},
    ],
)
def test_an_answer_to_another_search_is_refused(change: dict[str, Any]) -> None:
    config = RetrievalConfig(legs=(Leg.LEXICAL,), leg_limit=2)
    service = build(Scripted({}, **change), config=config)
    with pytest.raises(UpstreamDataError):
        ask(service, only=REFERRAL)


def test_an_index_replaced_during_the_request_is_an_engine_fault() -> None:
    class Moving(Scripted):
        def search(self, scope: SearchScope, query: SearchQuery, leg: Leg, limit: int) -> LegResult:
            found = super().search(scope, query, leg, limit)
            return replace(found, index_version=f"index_{len(self.calls)}")

    service = build(Moving({"referral": chunks("a")}))
    with pytest.raises(UpstreamDataError):
        ask(service, only=REFERRAL)


def test_search_and_neighbour_failures_are_raised() -> None:
    class Down(Scripted):
        def search(self, scope: SearchScope, query: SearchQuery, leg: Leg, limit: int) -> LegResult:
            raise UpstreamUnavailableError

    model = FakeReranker(last_first)
    with pytest.raises(UpstreamUnavailableError):
        ask(build(Down({}), reranker=model), only=REFERRAL)
    config = RetrievalConfig(context=ContextConfig(neighbours=1))
    engine = Scripted({"referral": chunks("a")})
    with pytest.raises(UpstreamUnavailableError):
        ask(build(engine, config=config), only=REFERRAL)


@pytest.mark.security
def test_a_request_for_another_patient_is_refused_before_any_search() -> None:
    engine = Scripted({"referral": chunks("a")})
    service = build(engine)
    with pytest.raises(ValidationError):
        service.retrieve(SCOPE, "q", {"only": REFERRAL}, patient=OTHER_SCOPE.patient)
    assert engine.calls == []


@pytest.mark.parametrize(
    ("question", "queries"),
    [
        (" ", {"only": REFERRAL}),
        ("q" * 1_001, {"only": REFERRAL}),
        ("q", {}),
        ("q", {" ": REFERRAL}),
        ("q", {"a": REFERRAL, "b": REFERRAL, "c": REFERRAL}),
    ],
)
def test_invalid_requests_are_refused_before_any_search(
    question: str, queries: dict[str, SearchQuery]
) -> None:
    engine = Scripted({})
    service = build(engine, config=RetrievalConfig(pool_limit=2))
    with pytest.raises(ValidationError):
        service.retrieve(SCOPE, question, queries, patient=PATIENT)
    assert engine.calls == []


@pytest.mark.parametrize(
    "change",
    [
        {"legs": ()},
        {"legs": (Leg.DENSE, Leg.DENSE)},
        {"leg_limit": 0},
        {"pool_limit": 0},
        {"rank_constant": 0},
    ],
)
def test_invalid_configurations_are_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        RetrievalConfig(**change)


def test_a_policy_answer_carries_the_patient_of_the_request() -> None:
    source = PolicySource("policy_1", "r1", "imaging", sha("policy"), NOW)
    engine = Scripted({"imaging": [indexed("p", source)]})
    service: RetrievalService[PolicySearchScope] = RetrievalService(engine, NoSiblings())
    scope = PolicySearchScope("policy_1", "r1", NOW)
    result = service.retrieve(scope, "q", {"only": IMAGING}, patient=PATIENT)
    evidence = result.context.passages[0].evidence
    assert (evidence.tenant_id, evidence.patient_id) == ("tenant_a", "patient_1")
    assert evidence.source_id == "policy_1"


def test_without_options_the_fixture_results_are_the_fused_order() -> None:
    corpus = load_corpus(FIXTURE_DIR / "fhir")
    engine: ExactRetriever[PatientSearchScope] = ExactRetriever(fixture_chunks(corpus))
    service = RetrievalService(engine, NoSiblings())
    query = SearchQuery("signed referral for the requested imaging service")
    checked = 0
    for bundle in corpus.bundles:
        if bundle.patient_id is None:
            continue
        owner = scope_for(bundle.patient_id, bundle.tenant_id)
        scope = PatientSearchScope(owner, datetime(2027, 1, 1, tzinfo=UTC))
        result = service.retrieve(scope, query.text, {"only": query}, patient=owner)
        fused = fuse([engine.search(scope, query, leg, 50) for leg in Leg], limit=50)
        expected = [c.item.chunk.chunk_id for c in fused]
        assert ranking(result) == expected
        assert packed(result) == expected[:8]
        for passage in result.context.passages:
            assert passage.evidence.patient_id == bundle.patient_id
            assert passage.evidence.tenant_id == bundle.tenant_id
        checked += len(expected)
    assert checked > 0
