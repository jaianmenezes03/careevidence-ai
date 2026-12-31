"""The graph of one run, as its reviewer sees it: records of the case and the links they state."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from careevidence.agents.graph.derive import derive_case_graph
from careevidence.agents.graph.model import CaseGraph, Edge
from careevidence.agents.graph.ports import MAX_NODES, TraversalLimitError
from careevidence.application.audit import AuditedReader
from careevidence.domain.audit import AuditAction
from careevidence.domain.entities import ActorContext, CaseRun, SyntheticCase
from careevidence.domain.errors import NotFoundError, UpstreamDataError, ValidationError
from careevidence.domain.fhir import FhirReference, FhirScope, PatientContext, SourcePointer
from careevidence.domain.ports import PatientContextPort


@dataclass(frozen=True, slots=True)
class RecordNode:
    """A record of the case, or one that a record names and the case does not hold."""

    reference: FhirReference
    pointer: SourcePointer | None = None
    title: str | None = field(default=None, repr=False)

    @property
    def node_id(self) -> str:
        return record_node_id(self.reference)


@dataclass(frozen=True, slots=True)
class RunGraph:
    """Every record of the case at ``as_of`` and every link between them."""

    run: CaseRun
    records: tuple[RecordNode, ...]
    links: tuple[Edge, ...]
    request: FhirReference


def record_node_id(reference: FhirReference) -> str:
    """Stable ID of an exact reference, so the same record keeps its ID in every run."""
    return f"rec_{hashlib.sha256(str(reference).encode()).hexdigest()[:40]}"


def link_ends(edge: Edge) -> tuple[FhirReference, FhirReference]:
    """The record that states a link, then the exact version it names, when the case has it."""
    found = edge.target_source
    return edge.source.reference, edge.target if found is None else found.reference


class ReadRunGraphUseCase:
    """Build the graph from the records on every read. Nothing here comes from a model.

    Requirements and citations enter with the draft of the run (H5), so they are absent now.
    """

    def __init__(self, records: PatientContextPort, reader: AuditedReader) -> None:
        self._records = records
        self._reader = reader

    def execute(self, actor: ActorContext, run: CaseRun, case: SyntheticCase) -> RunGraph:
        """Return the whole graph, or fail when it is over the limit. It is never cut."""

        def read() -> RunGraph:
            if (run.tenant_id, run.case_id) != (case.tenant_id, case.case_id):
                raise NotFoundError
            scope = FhirScope.for_actor(actor, case.patient_id)
            try:
                context = self._records.get_patient_context(
                    scope, case.service_request_ref, run.as_of
                )
                return _build(run, context, derive_case_graph(context))
            except (NotFoundError, ValidationError) as error:
                # The caller may see this run, so its missing record is a fault of the source.
                raise UpstreamDataError("The request of the run is not in the records.") from error

        graph = self._reader.read(
            actor, AuditAction.READ_GRAPH, run.run_id, read, run_id=run.run_id
        )
        if len(graph.records) > MAX_NODES:
            raise TraversalLimitError
        return graph


def _build(run: CaseRun, context: PatientContext, graph: CaseGraph) -> RunGraph:
    nodes = {
        view.pointer.reference: RecordNode(
            view.pointer.reference, view.pointer, dict(view.attributes).get("name")
        )
        for view in (context.request, *context.resources, *context.documents)
    }
    for edge in graph.edges:
        _, target = link_ends(edge)
        nodes.setdefault(target, RecordNode(target))
    ordered = sorted(nodes.values(), key=lambda node: str(node.reference))
    return RunGraph(run, tuple(ordered), graph.edges, graph.request.reference)
