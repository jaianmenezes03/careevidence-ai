"""One rerank over the union of sub-queries, and a visible fallback when it fails."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from structlog.testing import capture_logs

from careevidence.domain.errors import UpstreamDataError, ValidationError
from careevidence.domain.fhir import FhirScope
from careevidence.retrieval.contracts import Hit, Leg, LegResult, SearchQuery
from careevidence.retrieval.fusion import fuse
from careevidence.retrieval.ports import RerankerRateLimitedError, RerankerTimeoutError
from careevidence.retrieval.rerank import (
    DegradationReason,
    PooledCandidate,
    RerankResult,
    pool_sub_queries,
    rerank,
)
from careevidence.retrieval.scope import PatientSearchScope, PatientSource, Visibility
from tests.retrieval.builders import indexed, pointer

NOW = datetime(2026, 6, 1, tzinfo=UTC)
SCOPE = PatientSearchScope(FhirScope("actor", "tenant_a", "patient_1"), NOW)
SOURCE = PatientSource("tenant_a", "patient_1", pointer("doc.1", 1, NOW, NOW), "letter")
QUESTION = "zebra question"


class FakeReranker:
    """Runs one function and keeps every call. Never a source of reported metrics."""

    model_id = "fake@1"
    timeout_seconds = 1.0

    def __init__(self, answer: Callable[[Sequence[str]], Any]) -> None:
        self._answer = answer
        self.calls: list[tuple[str, tuple[str, ...]]] = []

    def score(self, query: str, passages: Sequence[str]) -> tuple[float, ...]:
        self.calls.append((query, tuple(passages)))
        scores: tuple[float, ...] = self._answer(passages)
        return scores


def ranked(leg: Leg, *names: str, about: str = "referral") -> LegResult:
    hits = tuple(Hit(indexed(n, SOURCE, f"passage {n}"), float(-i)) for i, n in enumerate(names))
    return LegResult(SCOPE, SearchQuery(about), leg, "test", "index_1", hits)


def pool_of(*names: str) -> tuple[PooledCandidate, ...]:
    return pool_sub_queries({"only": [ranked(Leg.LEXICAL, *names)]}, limit=50)


def pool_names(pool: Sequence[PooledCandidate]) -> list[str]:
    return [c.item.chunk.chunk_id for c in pool]


def names(result: RerankResult) -> list[str]:
    return [c.pooled.item.chunk.chunk_id for c in result.candidates]


def fail_with(error: Exception) -> Callable[[Sequence[str]], Any]:
    def answer(_: Sequence[str]) -> object:
        raise error

    return answer


def test_union_interleaves_sub_queries_and_keeps_who_found_what() -> None:
    pool = pool_sub_queries(
        {
            "referral": [ranked(Leg.LEXICAL, "a", "b", "c")],
            "imaging": [ranked(Leg.LEXICAL, "x", "b", about="imaging")],
        },
        limit=10,
    )
    # a and x are both first with the same score, so the chunk ID decides; b is second in both.
    assert pool_names(pool) == ["a", "x", "b", "c"]
    assert [c.rank for c in pool] == [1, 2, 3, 4]
    shared = pool[2]
    assert [(f.sub_query, f.candidate.rank) for f in shared.found_by] == [
        ("imaging", 2),
        ("referral", 2),
    ]


def test_union_prefers_the_higher_fused_score_at_the_same_rank() -> None:
    pool = pool_sub_queries(
        {
            "one_leg": [ranked(Leg.LEXICAL, "a")],
            "two_legs": [ranked(Leg.LEXICAL, "z"), ranked(Leg.DENSE, "z")],
        },
        limit=10,
    )
    assert pool_names(pool) == ["z", "a"]


def test_union_of_one_sub_query_is_the_fused_order() -> None:
    legs = [ranked(Leg.LEXICAL, "a", "b", "c"), ranked(Leg.DENSE, "c", "d")]
    pool = pool_sub_queries({"only": legs}, limit=3)
    assert [c.found_by[0].candidate for c in pool] == list(fuse(legs, limit=3))


def test_union_limit_keeps_every_sub_query() -> None:
    pool = pool_sub_queries(
        {
            "first": [ranked(Leg.LEXICAL, "a", "b", "c")],
            "second": [ranked(Leg.LEXICAL, "x", "y", about="imaging")],
        },
        limit=2,
    )
    assert pool_names(pool) == ["a", "x"]


def test_a_sub_query_with_one_leg_is_not_pushed_out_by_one_with_two() -> None:
    # b is second in both legs, 2/62, which is more than the 1/61 of x, first in a single leg.
    pool = pool_sub_queries(
        {
            "two_legs": [ranked(Leg.LEXICAL, "a", "b"), ranked(Leg.DENSE, "a", "b")],
            "one_leg": [ranked(Leg.LEXICAL, "x", about="imaging")],
        },
        limit=2,
    )
    assert pool_names(pool) == ["a", "x"]


def test_union_ignores_the_order_of_sub_queries() -> None:
    first, second = [ranked(Leg.LEXICAL, "a", "b")], [ranked(Leg.LEXICAL, "b", "c")]
    left = pool_sub_queries({"p": first, "q": second}, limit=5)
    assert left == pool_sub_queries({"q": second, "p": first}, limit=5)


@pytest.mark.security
@pytest.mark.parametrize(
    "change",
    [
        {"scope": replace(SCOPE, as_of=datetime(2026, 7, 1, tzinfo=UTC))},
        {"scope": PatientSearchScope(FhirScope("actor", "tenant_a", "patient_2"), NOW), "hits": ()},
        {"index_version": "index_2"},
        {"backend": "other"},
    ],
)
def test_sub_queries_of_another_scope_or_index_are_refused(change: dict[str, Any]) -> None:
    other = replace(ranked(Leg.LEXICAL, "b"), **change)
    with pytest.raises(ValidationError):
        pool_sub_queries({"p": [ranked(Leg.LEXICAL, "a")], "q": [other]}, limit=5)


def test_same_chunk_with_different_content_is_refused() -> None:
    changed = replace(ranked(Leg.LEXICAL), hits=(Hit(indexed("a", SOURCE, "something else"), 1.0),))
    with pytest.raises(ValidationError):
        pool_sub_queries({"p": [ranked(Leg.LEXICAL, "a")], "q": [changed]}, limit=5)


def test_invalid_pool_parameters_are_refused() -> None:
    with pytest.raises(ValidationError):
        pool_sub_queries({"p": [ranked(Leg.LEXICAL, "a")]}, limit=0)
    with pytest.raises(ValidationError):
        pool_sub_queries({"p": [ranked(Leg.LEXICAL, "a")], "q": [], "r": []}, limit=2)
    with pytest.raises(ValidationError):
        pool_sub_queries({" ": [ranked(Leg.LEXICAL, "a")]}, limit=5)
    assert pool_sub_queries({}, limit=5) == ()
    assert pool_sub_queries({"p": [], "q": [ranked(Leg.LEXICAL)]}, limit=5) == ()


def test_scores_reorder_the_whole_pool_in_one_call() -> None:
    model = FakeReranker(lambda _: (0.1, 0.9, 0.5))
    with capture_logs() as logs:
        result = rerank(QUESTION, pool_of("a", "b", "c"), model)
    assert names(result) == ["b", "c", "a"]
    assert [(c.rank, c.score, c.pooled.rank) for c in result.candidates] == [
        (1, 0.9, 2),
        (2, 0.5, 3),
        (3, 0.1, 1),
    ]
    assert model.calls == [(QUESTION, ("passage a", "passage b", "passage c"))]
    assert (result.model_id, result.degradation, logs) == ("fake@1", None, [])


def test_equal_scores_keep_the_pool_order() -> None:
    result = rerank(QUESTION, pool_of("c", "a", "b"), FakeReranker(lambda p: (0.5,) * len(p)))
    assert names(result) == ["c", "a", "b"]


def test_an_empty_pool_calls_no_model() -> None:
    model = FakeReranker(fail_with(RuntimeError()))
    result = rerank(QUESTION, (), model)
    assert (result.candidates, result.degradation, model.calls) == ((), None, [])


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (fail_with(RerankerTimeoutError()), DegradationReason.TIMEOUT),
        (fail_with(TimeoutError()), DegradationReason.TIMEOUT),
        (fail_with(RerankerRateLimitedError()), DegradationReason.RATE_LIMITED),
        (fail_with(RuntimeError("passage a leaked")), DegradationReason.RUNTIME_ERROR),
        (fail_with(UpstreamDataError()), DegradationReason.RUNTIME_ERROR),
        (lambda _: (0.1, 0.2), DegradationReason.MALFORMED_OUTPUT),
        (lambda _: (0.1, 0.2, 0.3, 0.4), DegradationReason.MALFORMED_OUTPUT),
        (lambda _: (0.1, float("nan"), 0.3), DegradationReason.MALFORMED_OUTPUT),
        (lambda _: (0.1, float("inf"), 0.3), DegradationReason.MALFORMED_OUTPUT),
        (lambda _: (0.1, "0.2", 0.3), DegradationReason.MALFORMED_OUTPUT),
        (lambda _: (0.1, True, 0.3), DegradationReason.MALFORMED_OUTPUT),
        (lambda _: None, DegradationReason.MALFORMED_OUTPUT),
        (lambda _: {0.1: "a", 0.2: "b", 0.3: "c"}, DegradationReason.MALFORMED_OUTPUT),
    ],
)
def test_every_failure_returns_the_pool_order_with_one_record(
    answer: Callable[[Sequence[str]], Any], reason: DegradationReason
) -> None:
    model = FakeReranker(answer)
    pool = pool_of("a", "b", "c")
    ticks = iter([10.0, 10.25])
    with capture_logs() as logs:
        result = rerank(QUESTION, pool, model, clock=lambda: next(ticks))
    assert [c.pooled for c in result.candidates] == list(pool)
    assert [(c.rank, c.score) for c in result.candidates] == [(1, None), (2, None), (3, None)]
    assert result.degradation is not None
    assert (result.degradation.reason, result.degradation.elapsed_ms) == (reason, 250.0)
    assert len(model.calls) == 1
    assert logs == [
        {
            "event": "reranker_degraded",
            "log_level": "warning",
            "reranker_degraded": True,
            "reason": reason.value,
            "model_id": "fake@1",
            "elapsed_ms": 250.0,
            "pool_size": 3,
        }
    ]
    assert "passage" not in json.dumps(logs) and QUESTION not in json.dumps(logs)


def test_a_stopped_process_is_not_a_degradation() -> None:
    def stop(_: Sequence[str]) -> object:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        rerank(QUESTION, pool_of("a"), FakeReranker(stop))


def test_the_date_warning_survives_reranking() -> None:
    undated = replace(SOURCE, pointer=pointer("doc.1", 1, NOW, None))
    leg = replace(ranked(Leg.LEXICAL), hits=(Hit(indexed("a", undated), 1.0),))
    pool = pool_sub_queries({"p": [leg]}, limit=5)
    result = rerank(QUESTION, pool, FakeReranker(lambda _: (1.0,)))
    assert result.candidates[0].pooled.visibility is Visibility.UNDATED


@given(st.lists(st.floats(allow_nan=False, allow_infinity=False), min_size=1, max_size=8))
def test_reranking_only_reorders(scores: list[float]) -> None:
    pool = pool_of(*"abcdefgh"[: len(scores)])
    result = rerank(QUESTION, pool, FakeReranker(lambda _: tuple(scores)))
    assert sorted(names(result)) == pool_names(pool)
    assert [c.rank for c in result.candidates] == list(range(1, len(pool) + 1))
    assert [c.score for c in result.candidates] == sorted(scores, reverse=True)
