"""Queries, engine results and ranked candidates shared by every search backend."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from itertools import pairwise
from math import isfinite

from careevidence.domain.documents import ChildChunk
from careevidence.domain.errors import UpstreamDataError
from careevidence.domain.fhir import FhirReference
from careevidence.domain.validation import require
from careevidence.retrieval.scope import PatientSource, SearchScope, Source, Visibility

MAX_QUERY_CHARS = 1_000


class Leg(StrEnum):
    """Independent ways to rank the same authorized chunks."""

    LEXICAL = "lexical"
    DENSE = "dense"


@dataclass(frozen=True, slots=True)
class SearchQuery:
    """Plain text plus a closed set of filters. The text is never engine syntax."""

    text: str = field(repr=False)
    document_type: str | None = None
    encounter: FhirReference | None = None

    def __post_init__(self) -> None:
        require(bool(self.text.strip()), "Query text is mandatory.")
        require(len(self.text) <= MAX_QUERY_CHARS, "Query text is too long.")

    def matches(self, source: Source) -> bool:
        """Policy sources have no document type or encounter, so those filters exclude them."""
        if self.document_type is None and self.encounter is None:
            return True
        return (
            isinstance(source, PatientSource)
            and self.document_type in {None, source.document_type}
            and (self.encounter is None or self.encounter in source.encounters)
        )


@dataclass(frozen=True, slots=True)
class IndexedChunk:
    """A chunk with the source facts the filters use. Citations use ``chunk.sources``."""

    chunk: ChildChunk
    source: Source


@dataclass(frozen=True, slots=True)
class Hit:
    """One engine result. The score only orders hits of the same leg."""

    item: IndexedChunk
    score: float

    def __post_init__(self) -> None:
        require(isfinite(self.score), "Search score must be a finite number.")


@dataclass(frozen=True, slots=True)
class LegResult:
    """Ranked hits of one leg, best first, checked against the scope that asked for them.

    An engine that returns a chunk outside the scope, the time or the filters is broken or
    stale. The whole result is refused: dropping the hit would hide the problem.
    """

    scope: SearchScope
    query: SearchQuery
    leg: Leg
    backend: str
    index_version: str
    hits: tuple[Hit, ...]

    def __post_init__(self) -> None:
        require(bool(self.backend and self.index_version), "Search backend must be identified.")
        for hit in self.hits:
            source = hit.item.source
            if self.scope.visibility(source) in {Visibility.FOREIGN, Visibility.OUT_OF_TIME}:
                raise UpstreamDataError
            if not self.query.matches(source):
                raise UpstreamDataError
        ids = [hit.item.chunk.chunk_id for hit in self.hits]
        if len(ids) != len(set(ids)) or any(a.score < b.score for a, b in pairwise(self.hits)):
            raise UpstreamDataError


@dataclass(frozen=True, slots=True)
class Placement:
    """Where one leg ranked a candidate. Ranks start at 1."""

    leg: Leg
    rank: int
    score: float


@dataclass(frozen=True, slots=True)
class Candidate:
    """A fused candidate and how it got there."""

    item: IndexedChunk
    rank: int
    fused_score: float
    placements: tuple[Placement, ...]
    visibility: Visibility

    def __post_init__(self) -> None:
        require(self.rank >= 1, "Ranks start at 1.")
        require(bool(self.placements), "A candidate must come from at least one leg.")
