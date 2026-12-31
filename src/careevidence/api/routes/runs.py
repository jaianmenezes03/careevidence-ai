"""Reads of one case run."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from careevidence.agents.graph.run_graph import RecordNode, RunGraph, link_ends, record_node_id
from careevidence.api.document_reads import OpenDocumentReads
from careevidence.api.identity import resolve_actor
from careevidence.api.problems import problem_responses
from careevidence.application.cases import GetRunUseCase
from careevidence.domain.entities import RequirementStatus

router = APIRouter(prefix="/v1/runs", tags=["runs"])


class RequestNodeDTO(BaseModel):
    kind: Literal["request"] = "request"
    node_id: str
    reference: str


class RequirementNodeDTO(BaseModel):
    kind: Literal["requirement"] = "requirement"
    node_id: str
    requirement_id: str
    status: RequirementStatus


class EvidenceNodeDTO(BaseModel):
    kind: Literal["evidence"] = "evidence"
    node_id: str
    evidence_id: str
    quote: str


class SourceNodeDTO(BaseModel):
    """``in_case`` is false for a record that another one names and the case does not hold."""

    kind: Literal["source"] = "source"
    node_id: str
    source_type: Literal["document", "fhir", "policy"]
    reference: str
    title: str | None
    in_case: bool
    version: str | None
    recorded_at: datetime | None
    effective_at: datetime | None


class _EdgeDTO(BaseModel):
    edge_id: str
    source_node: str = Field(serialization_alias="from")
    target_node: str = Field(serialization_alias="to")


class RequiresEdgeDTO(_EdgeDTO):
    kind: Literal["requires"] = "requires"


class CitesEdgeDTO(_EdgeDTO):
    """``supported`` is null when nobody checked the citation."""

    kind: Literal["cites"] = "cites"
    supported: bool | None


class QuotedFromEdgeDTO(_EdgeDTO):
    kind: Literal["quoted_from"] = "quoted_from"


class ReplacesEdgeDTO(_EdgeDTO):
    kind: Literal["replaces"] = "replaces"


class LinkedToEdgeDTO(_EdgeDTO):
    """A link that a record states. ``relation`` is its name in the case graph (ADR-032)."""

    kind: Literal["linked_to"] = "linked_to"
    relation: str


type NodeDTO = Annotated[
    RequestNodeDTO | RequirementNodeDTO | EvidenceNodeDTO | SourceNodeDTO,
    Field(discriminator="kind"),
]
type EdgeDTO = Annotated[
    RequiresEdgeDTO | CitesEdgeDTO | QuotedFromEdgeDTO | ReplacesEdgeDTO | LinkedToEdgeDTO,
    Field(discriminator="kind"),
]


class EvidenceGraphDTO(BaseModel):
    """``draft_revision`` 0 means that the run has no draft yet.

    The graph then has the request, the records and their links, without requirements or
    citations. Their absence says nothing about the documentation of the case.
    """

    run_id: str
    case_id: str
    draft_revision: int
    as_of: datetime
    nodes: list[NodeDTO]
    edges: list[EdgeDTO]


def _source_dto(node: RecordNode) -> SourceNodeDTO:
    pointer = node.pointer
    return SourceNodeDTO(
        node_id=node.node_id,
        source_type="fhir",
        reference=str(node.reference),
        title=node.title,
        in_case=pointer is not None,
        version=None if pointer is None else pointer.reference.version,
        recorded_at=None if pointer is None else pointer.recorded_at,
        effective_at=None if pointer is None else pointer.effective_at,
    )


def _to_dto(graph: RunGraph) -> EvidenceGraphDTO:
    request = RequestNodeDTO(node_id=f"req_{graph.run.run_id}", reference=str(graph.request))
    edges: list[EdgeDTO] = []
    for link in graph.links:
        source, target = map(record_node_id, link_ends(link))
        edges.append(
            LinkedToEdgeDTO(
                edge_id=link.edge_id,
                source_node=source,
                target_node=target,
                relation=link.kind.value,
            )
        )
    return EvidenceGraphDTO(
        run_id=graph.run.run_id,
        case_id=graph.run.case_id,
        draft_revision=graph.run.draft_revision,
        as_of=graph.run.as_of,
        nodes=[request, *map(_source_dto, graph.records)],
        edges=edges,
    )


@router.get(
    "/{run_id}/evidence-graph",
    response_model=EvidenceGraphDTO,
    responses=problem_responses(400, 401, 404, 502),
)
def read_evidence_graph(run_id: str, request: Request, response: Response) -> EvidenceGraphDTO:
    """Return how the records of a run are linked. A graph over the limit is an error."""
    actor = resolve_actor(request)
    get_run: GetRunUseCase = request.app.state.get_run_use_case
    run, case = get_run.execute(actor, run_id)
    open_reads: OpenDocumentReads = request.app.state.open_document_reads
    graph = open_reads().run_graph.execute(actor, run, case)
    response.headers["Cache-Control"] = "private, no-store"
    return _to_dto(graph)
