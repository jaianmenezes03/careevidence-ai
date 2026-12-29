"""Reference implementation of the traversal, which every other store must match."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import datetime

from careevidence.agents.graph.model import CaseGraph
from careevidence.agents.graph.ports import (
    SHARED_TYPES,
    CaseScope,
    Direction,
    GraphPath,
    Hop,
    Traversal,
    TraversalLimitError,
    TraversalQuery,
)
from careevidence.domain.errors import NotFoundError
from careevidence.domain.fhir import FhirReference, SourcePointer, to_fhir_id
from careevidence.domain.validation import require

type _Key = tuple[str, str, str, datetime]
type _Hops = dict[FhirReference, list[Hop]]


class InMemoryCaseGraphStore:
    """Holds case graphs by tenant, patient, request and point in time."""

    def __init__(self, graphs: Iterable[CaseGraph]) -> None:
        self._graphs: dict[_Key, CaseGraph] = {}
        for graph in graphs:
            key = (
                graph.tenant_id,
                graph.patient_id,
                graph.request.reference.resource_id,
                graph.as_of,
            )
            require(key not in self._graphs, "A case has one graph for each point in time.")
            self._graphs[key] = graph

    def traverse(self, scope: CaseScope, query: TraversalQuery) -> Traversal:
        patient = scope.patient
        graph = self._graphs.get(
            (patient.tenant_id, patient.patient_id, to_fhir_id(scope.request_id), scope.as_of)
        )
        if graph is None:
            raise NotFoundError
        root = _find_root(graph, query.root)
        return Traversal(root, tuple(_walk(root, _allowed_hops(graph, query), query)))


def _find_root(graph: CaseGraph, wanted: FhirReference) -> SourcePointer:
    held = {graph.request}
    for edge in graph.edges:
        held.add(edge.source)
        if edge.target_source is not None:
            held.add(edge.target_source)
    for pointer in held:
        if wanted in {pointer.reference, pointer.reference.unversioned()}:
            if wanted.resource_type in SHARED_TYPES:
                break
            return pointer
    raise NotFoundError


def _allowed_hops(graph: CaseGraph, query: TraversalQuery) -> _Hops:
    hops: _Hops = {}
    for edge in sorted(graph.edges, key=lambda e: e.edge_id):
        if edge.kind not in query.kinds:
            continue
        if query.direction is not Direction.INCOMING:
            _add(hops, Hop(edge))
        # An unresolved target is only a name: the case does not hold a record to continue from.
        if query.direction is not Direction.OUTGOING and edge.is_resolved:
            _add(hops, Hop(edge, backward=True))
    return hops


def _add(hops: _Hops, hop: Hop) -> None:
    if hop.start.resource_type not in SHARED_TYPES:
        hops.setdefault(hop.start, []).append(hop)


def _walk(root: SourcePointer, hops: _Hops, query: TraversalQuery) -> Iterator[GraphPath]:
    """Go level by level. Both loops keep edge ID order, so the first path found is the chosen one.

    It looks one level past the depth limit, to tell a complete answer from a cut one.
    """
    seen = {root.reference}
    level: list[tuple[FhirReference, tuple[Hop, ...]]] = [(root.reference, ())]
    for depth in range(1, query.max_depth + 2):
        following: list[tuple[FhirReference, tuple[Hop, ...]]] = []
        for node, path in level:
            for hop in hops.get(node, []):
                if hop.end in seen:
                    continue
                if depth > query.max_depth or len(seen) > query.max_nodes:
                    raise TraversalLimitError
                seen.add(hop.end)
                following.append((hop.end, (*path, hop)))
        yield from (GraphPath(path) for _, path in following)
        level = following
