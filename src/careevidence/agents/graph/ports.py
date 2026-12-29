"""Bounded, single-case graph traversal: the query, the answer and the store port (ADR-032)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from careevidence.agents.graph.model import Edge, EdgeKind
from careevidence.domain.errors import CareEvidenceError
from careevidence.domain.fhir import FhirReference, FhirScope, ResourceType, SourcePointer
from careevidence.domain.validation import require, require_aware, require_domain_id

MAX_DEPTH = 6
MAX_NODES = 200

# Many patients of a tenant point to these records, so a path may end at one but never cross it.
SHARED_TYPES = frozenset(
    {ResourceType.ORGANIZATION, ResourceType.PRACTITIONER, ResourceType.QUESTIONNAIRE}
)


class TraversalLimitError(CareEvidenceError):
    """Raised instead of a partial answer, which could be read as missing evidence."""

    def __init__(self) -> None:
        super().__init__("The traversal reached its limit.", code="traversal_limit")


class Direction(StrEnum):
    """Which way to follow an edge, relative to the record that states it."""

    OUTGOING = "outgoing"
    INCOMING = "incoming"
    BOTH = "both"


@dataclass(frozen=True, slots=True)
class CaseScope:
    """The one case a traversal may read. The trusted host builds it, never the model."""

    patient: FhirScope
    request_id: str
    as_of: datetime

    def __post_init__(self) -> None:
        require_domain_id(self.request_id)
        require_aware(self.as_of, "as_of")


@dataclass(frozen=True, slots=True)
class TraversalQuery:
    """Where to start, which relationships to follow and how far."""

    root: FhirReference
    kinds: frozenset[EdgeKind]
    direction: Direction
    max_depth: int
    max_nodes: int

    def __post_init__(self) -> None:
        require(bool(self.kinds), "At least one relationship kind is mandatory.")
        require(1 <= self.max_depth <= MAX_DEPTH, "Traversal depth is out of range.")
        require(1 <= self.max_nodes <= MAX_NODES, "Traversal node limit is out of range.")


@dataclass(frozen=True, slots=True)
class Hop:
    """One edge, followed from its source or, when ``backward``, from its target."""

    edge: Edge
    backward: bool = False

    @property
    def start(self) -> FhirReference:
        return _target(self.edge) if self.backward else self.edge.source.reference

    @property
    def end(self) -> FhirReference:
        """Exact version when the case holds the record, else the reference as written."""
        return self.edge.source.reference if self.backward else _target(self.edge)


@dataclass(frozen=True, slots=True)
class GraphPath:
    """An unbroken chain of hops. Each one carries the origin of its relationship."""

    hops: tuple[Hop, ...]

    def __post_init__(self) -> None:
        require(bool(self.hops), "A path needs at least one hop.")
        require(
            all(a.end == b.start for a, b in zip(self.hops, self.hops[1:], strict=False)),
            "The hops of a path must be connected.",
        )

    @property
    def end(self) -> FhirReference:
        return self.hops[-1].end


@dataclass(frozen=True, slots=True)
class Traversal:
    """Every record reached from ``root``, each with one shortest path.

    Paths are ordered by length and then by edge IDs. The same order picks one path when a record
    has several of the same length, so every store gives the same answer.
    """

    root: SourcePointer
    paths: tuple[GraphPath, ...]


class CaseGraphStore(Protocol):
    """Reads stored case graphs. Building them is not part of this port."""

    def traverse(self, scope: CaseScope, query: TraversalQuery) -> Traversal:
        """Follow the allowed edges of one case.

        Raises ``NotFoundError`` when the case or the root is absent, out of scope or shared, with
        no difference between them. Raises ``TraversalLimitError`` when more records are reachable
        than the limits allow.
        """
        ...


def _target(edge: Edge) -> FhirReference:
    return edge.target if edge.target_source is None else edge.target_source.reference
