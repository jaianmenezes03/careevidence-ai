"""Ports for search engines and models. Adapters implement them outside this package."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from careevidence.retrieval.contracts import Leg, LegResult, SearchQuery
from careevidence.retrieval.scope import PatientSearchScope, PolicySearchScope


class RetrieverPort[S: (PatientSearchScope, PolicySearchScope)](Protocol):
    """Search over one kind of source.

    The adapter filters by scope, time and query inside the engine, before ranking. A search
    with no match returns no hits. An engine that cannot answer raises
    ``UpstreamUnavailableError``; it never looks like an empty result.
    """

    def search(self, scope: S, query: SearchQuery, leg: Leg, limit: int) -> LegResult: ...


class EncoderPort(Protocol):
    """Text encoder. Queries and passages may need different preparation."""

    @property
    def model_id(self) -> str:
        """Model name and pinned revision."""
        ...

    @property
    def dimension(self) -> int: ...

    def encode_query(self, text: str) -> tuple[float, ...]: ...

    def encode_passages(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]: ...


class RerankerPort(Protocol):
    """Scores passages for one query, in the order given. Scores are not confidence."""

    @property
    def model_id(self) -> str: ...

    def score(self, query: str, passages: Sequence[str]) -> tuple[float, ...]: ...
