"""Reference implementation of the traversal, which every other store must match."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from careevidence.agents.graph.model import CaseGraph
from careevidence.agents.graph.ports import CaseScope, Traversal, TraversalQuery
from careevidence.agents.graph.traverse import traverse_graph
from careevidence.domain.errors import NotFoundError
from careevidence.domain.fhir import to_fhir_id
from careevidence.domain.validation import require

type _Key = tuple[str, str, str, datetime]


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
        return traverse_graph(graph, query)
