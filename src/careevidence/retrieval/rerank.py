"""One rerank over all sub-queries of a request, with a visible fallback when it fails.

Only the model call may fail softly. Search and scope failures happen before it and are raised.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from time import perf_counter

from careevidence.domain.validation import require
from careevidence.retrieval.contracts import Candidate, IndexedChunk, LegResult
from careevidence.retrieval.fusion import DEFAULT_RANK_CONSTANT, fuse
from careevidence.retrieval.ports import (
    RerankerPort,
    RerankerRateLimitedError,
    RerankerTimeoutError,
)
from careevidence.retrieval.scope import Visibility
from careevidence.telemetry import get_logger


@dataclass(frozen=True, slots=True)
class Finding:
    """The place one sub-query gave to a chunk."""

    sub_query: str
    candidate: Candidate


@dataclass(frozen=True, slots=True)
class PooledCandidate:
    """A chunk of the union, once, with every sub-query that found it."""

    item: IndexedChunk
    rank: int
    visibility: Visibility
    found_by: tuple[Finding, ...]


class DegradationReason(StrEnum):
    TIMEOUT = "timeout"
    RATE_LIMITED = "rate_limited"
    RUNTIME_ERROR = "runtime_error"
    MALFORMED_OUTPUT = "malformed_output"


@dataclass(frozen=True, slots=True)
class Degradation:
    """Why the model order was not used, and how long the failed call took."""

    reason: DegradationReason
    elapsed_ms: float


@dataclass(frozen=True, slots=True)
class RerankedCandidate:
    """A pooled candidate in its final order. Without a model answer there is no score."""

    pooled: PooledCandidate
    rank: int
    score: float | None


@dataclass(frozen=True, slots=True)
class RerankResult:
    """The whole pool, reordered or, when ``degradation`` is set, in its original order."""

    candidates: tuple[RerankedCandidate, ...]
    model_id: str
    degradation: Degradation | None


def pool_sub_queries(
    searches: Mapping[str, Sequence[LegResult]],
    *,
    limit: int,
    rank_constant: int = DEFAULT_RANK_CONSTANT,
) -> tuple[PooledCandidate, ...]:
    """Fuse each named sub-query, then merge them into one pool without repeated chunks.

    Chunks are ordered by their best rank in any sub-query, then by fused score and chunk ID.
    The first chunk of every sub-query therefore comes before any second one, and a limit of
    at least one chunk per sub-query keeps all of them represented.
    """
    require(limit >= max(1, len(searches)), "Pool limit must fit every sub-query.")
    require(all(name.strip() for name in searches), "Every sub-query needs a name.")
    legs = [leg for results in searches.values() for leg in results]
    require(
        all(
            (leg.scope, leg.backend, leg.index_version)
            == (legs[0].scope, legs[0].backend, legs[0].index_version)
            for leg in legs
        ),
        "Only sub-queries of the same scope and index can be pooled.",
    )
    found: dict[str, list[Finding]] = {}
    for name in sorted(searches):
        for candidate in fuse(searches[name], limit=limit, rank_constant=rank_constant):
            findings = found.setdefault(candidate.item.chunk.chunk_id, [])
            require(
                not findings or findings[0].candidate.item == candidate.item,
                "Sub-queries disagree about the same chunk.",
            )
            findings.append(Finding(name, candidate))

    def order(chunk_id: str) -> tuple[int, float, str]:
        places = [f.candidate for f in found[chunk_id]]
        return min(p.rank for p in places), -max(p.fused_score for p in places), chunk_id

    return tuple(
        PooledCandidate(
            item=found[chunk_id][0].candidate.item,
            rank=rank,
            visibility=found[chunk_id][0].candidate.visibility,
            found_by=tuple(found[chunk_id]),
        )
        for rank, chunk_id in enumerate(sorted(found, key=order)[:limit], start=1)
    )


def rerank(
    question: str,
    pool: Sequence[PooledCandidate],
    reranker: RerankerPort,
    *,
    clock: Callable[[], float] = perf_counter,
) -> RerankResult:
    """Order the whole pool with one model call. Cutting it down is a later step.

    Any failure of the model keeps the pool order, without a retry, and leaves one record that
    holds no text of the question, the passages or the error.
    """
    if not pool:
        return RerankResult((), reranker.model_id, None)
    started = clock()
    scores: tuple[float, ...] | None = None
    try:
        scores = _checked(reranker.score(question, [c.item.chunk.text for c in pool]), len(pool))
        reason = DegradationReason.MALFORMED_OUTPUT
    except (RerankerTimeoutError, TimeoutError):
        reason = DegradationReason.TIMEOUT
    except RerankerRateLimitedError:
        reason = DegradationReason.RATE_LIMITED
    except Exception:  # any fault of the model must leave retrieval working (ADR-005)
        reason = DegradationReason.RUNTIME_ERROR
    if scores is None:
        degradation = Degradation(reason, round((clock() - started) * 1000, 3))
        get_logger(__name__).warning(
            "reranker_degraded",
            reranker_degraded=True,
            reason=reason.value,
            model_id=reranker.model_id,
            elapsed_ms=degradation.elapsed_ms,
            pool_size=len(pool),
        )
        kept = tuple(RerankedCandidate(c, rank, None) for rank, c in enumerate(pool, start=1))
        return RerankResult(kept, reranker.model_id, degradation)
    # The sort is stable, so equal scores keep the pool order.
    ordered = sorted(zip(pool, scores, strict=True), key=lambda pair: -pair[1])
    return RerankResult(
        tuple(RerankedCandidate(c, rank, s) for rank, (c, s) in enumerate(ordered, start=1)),
        reranker.model_id,
        None,
    )


def _checked(raw: object, expected: int) -> tuple[float, ...] | None:
    """Accept only one finite float per passage; anything else is not an answer.

    Scores are matched by position, so a missing or extra score would shift all the others.
    """
    if not isinstance(raw, tuple) or len(raw) != expected:
        return None
    if not all(isinstance(score, float) and isfinite(score) for score in raw):
        return None
    return raw
