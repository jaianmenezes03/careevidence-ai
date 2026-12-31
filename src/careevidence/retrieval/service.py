"""The retrieval path: search every sub-query, fuse, rerank if a model is given, pack.

Queries are built by the server and routed by the caller. Structured records, such as coverage,
are read from FHIR and never searched here.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from careevidence.domain.errors import UpstreamDataError, ValidationError
from careevidence.domain.fhir import FhirScope
from careevidence.domain.validation import require
from careevidence.retrieval.context import (
    ContextConfig,
    EvidenceContext,
    SiblingPort,
    build_context,
)
from careevidence.retrieval.contracts import MAX_QUERY_CHARS, Leg, LegResult, SearchQuery
from careevidence.retrieval.fusion import DEFAULT_RANK_CONSTANT
from careevidence.retrieval.ports import RerankerPort, RetrieverPort
from careevidence.retrieval.rerank import (
    Degradation,
    PooledCandidate,
    RerankedCandidate,
    pool_sub_queries,
    rerank,
)
from careevidence.retrieval.scope import PatientSearchScope, PolicySearchScope


@dataclass(frozen=True, slots=True)
class RetrievalConfig:
    """Legs, pool sizes and context budget. The initial sizes come from ADR-005."""

    legs: tuple[Leg, ...] = (Leg.LEXICAL, Leg.DENSE)
    leg_limit: int = 50
    pool_limit: int = 50
    rank_constant: int = DEFAULT_RANK_CONSTANT
    context: ContextConfig = field(default_factory=ContextConfig)

    def __post_init__(self) -> None:
        require(bool(self.legs), "Retrieval needs at least one leg.")
        require(len(set(self.legs)) == len(self.legs), "Each leg can be used only once.")
        require(self.leg_limit >= 1 and self.pool_limit >= 1, "Pool sizes must be positive.")
        require(self.rank_constant >= 1, "Rank constant must be positive.")


class SubQueryOutcome(StrEnum):
    """What happened to the chunks of one sub-query. It does not judge their relevance."""

    IN_CONTEXT = "in_context"
    LEFT_OUT = "left_out"  # chunks were found, but none is in the context
    NOTHING_FOUND = "nothing_found"


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    """Evidence for one request, with the whole ranking behind it.

    ``config_sha256`` is the hash of the manifest, or nothing when no manifest was used.
    """

    context: EvidenceContext
    ranking: tuple[RerankedCandidate, ...]
    outcomes: Mapping[str, SubQueryOutcome]
    backend: str
    index_version: str
    reranker_id: str | None
    degradation: Degradation | None
    config_sha256: str | None


class RetrievalService[S: (PatientSearchScope, PolicySearchScope)]:
    """Answers one request over one kind of source.

    A search, scope or neighbour failure is raised. Only the reranker may fail softly.
    """

    def __init__(
        self,
        retriever: RetrieverPort[S],
        siblings: SiblingPort,
        *,
        reranker: RerankerPort | None = None,
        config: RetrievalConfig | None = None,
        config_sha256: str | None = None,
    ) -> None:
        self._retriever: RetrieverPort[S] = retriever
        self._siblings = siblings
        self._reranker = reranker
        self._config = config or RetrievalConfig()
        self._config_sha256 = config_sha256

    def retrieve(
        self,
        scope: S,
        question: str,
        sub_queries: Mapping[str, SearchQuery],
        *,
        patient: FhirScope,
    ) -> RetrievalResult:
        """Search all sub-queries and rank them together against ``question``.

        ``patient`` is who the evidence is for, also when the source is a public policy.
        """
        config = self._config
        require(bool(question.strip()), "Question is mandatory.")
        require(len(question) <= MAX_QUERY_CHARS, "Question is too long.")
        require(bool(sub_queries), "At least one sub-query is needed.")
        require(all(name.strip() for name in sub_queries), "Every sub-query needs a name.")
        require(len(sub_queries) <= config.pool_limit, "Too many sub-queries for the pool.")
        require(
            not isinstance(scope, PatientSearchScope) or scope.patient == patient,
            "Evidence and search must be for the same patient.",
        )

        searches = {
            name: [self._search(scope, query, leg) for leg in config.legs]
            for name, query in sub_queries.items()
        }
        pool = _pool(searches, config)
        degradation = None
        if self._reranker is None:
            ranking = tuple(RerankedCandidate(c, rank, None) for rank, c in enumerate(pool, 1))
        else:
            result = rerank(question, pool, self._reranker)
            ranking, degradation = result.candidates, result.degradation
        context = build_context(
            scope,
            [candidate.pooled.item for candidate in ranking],
            self._siblings,
            patient=patient,
            config=config.context,
        )
        first = next(iter(searches.values()))[0]
        return RetrievalResult(
            context=context,
            ranking=ranking,
            outcomes=_outcomes(searches, pool, context),
            backend=first.backend,
            index_version=first.index_version,
            reranker_id=None if self._reranker is None else self._reranker.model_id,
            degradation=degradation,
            config_sha256=self._config_sha256,
        )

    def _search(self, scope: S, query: SearchQuery, leg: Leg) -> LegResult:
        """Refuse an answer to another search. Its own checks would accept its own scope."""
        limit = self._config.leg_limit
        result = self._retriever.search(scope, query, leg, limit)
        if (result.scope, result.query, result.leg) != (scope, query, leg):
            raise UpstreamDataError
        if len(result.hits) > limit:
            raise UpstreamDataError
        return result


def _pool(
    searches: Mapping[str, Sequence[LegResult]], config: RetrievalConfig
) -> tuple[PooledCandidate, ...]:
    """The request was already checked, so what cannot be pooled is a fault of the engine.

    One example is an index that was replaced between two searches of the same request.
    """
    try:
        return pool_sub_queries(
            searches, limit=config.pool_limit, rank_constant=config.rank_constant
        )
    except ValidationError as exc:
        raise UpstreamDataError from exc


def _outcomes(
    searches: Mapping[str, Sequence[LegResult]],
    pool: Sequence[PooledCandidate],
    context: EvidenceContext,
) -> dict[str, SubQueryOutcome]:
    packed = {passage.item.chunk.chunk_id for passage in context.passages}
    covered = {
        finding.sub_query
        for candidate in pool
        if candidate.item.chunk.chunk_id in packed
        for finding in candidate.found_by
    }
    return {
        name: SubQueryOutcome.IN_CONTEXT
        if name in covered
        else SubQueryOutcome.LEFT_OUT
        if any(leg.hits for leg in legs)
        else SubQueryOutcome.NOTHING_FOUND
        for name, legs in searches.items()
    }
