"""Reads of one case run."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field

from careevidence.agents.graph.run_graph import RecordNode, RunGraph, link_ends, record_node_id
from careevidence.agents.policy.permissions import (
    BlockedAction,
    ReadRunPermissionsUseCase,
    ToolDenial,
    ToolPermission,
)
from careevidence.api.cursor import decode_audit_cursor, encode_audit_cursor
from careevidence.api.document_reads import OpenDocumentReads
from careevidence.api.identity import resolve_actor
from careevidence.api.problems import DOMAIN_VALIDATION, problem_responses
from careevidence.application.cases import GetRunUseCase
from careevidence.domain.audit import AuditEvent, AuditFilter, AuditOutcome
from careevidence.domain.entities import RequirementStatus, ReviewDecision, Role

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


class ToolLimitsDTO(BaseModel):
    """The most that one call may return or take. A bigger answer is refused, never cut."""

    records: int
    bytes: int
    seconds: float


class ToolPermissionDTO(BaseModel):
    """``denied_reason`` is null for an allowed tool. Every tool only reads."""

    name: str
    version: str
    description: str
    definition_sha256: str
    access: Literal["read"] = "read"
    limits: ToolLimitsDTO
    state: Literal["allowed", "denied"]
    denied_reason: ToolDenial | None


class RunPermissionsDTO(BaseModel):
    """What the caller may do in this run at ``observed_at``. The server decides again each time.

    ``human_only`` does not say that this person may decide now: that depends on the draft.
    """

    run_id: str
    case_id: str
    observed_at: datetime
    roles: list[Role]
    tools: list[ToolPermissionDTO]
    human_only: list[ReviewDecision]
    always_blocked: list[BlockedAction]


class AuditEventDTO(BaseModel):
    """One access, only with IDs and codes. ``reason`` is null, because no event has one yet."""

    audit_id: str
    created_at: datetime
    actor_id: str
    action: str
    resource_ref: str
    outcome: AuditOutcome
    reason: str | None
    correlation_id: str


class RunAuditDTO(BaseModel):
    """The newest events first. ``next_after`` is null on the last page.

    It has the reads that named this run. A read made outside the run is not here, so an empty
    list does not prove that nobody read the records.
    """

    run_id: str
    items: list[AuditEventDTO]
    next_after: str | None


def _tool_dto(tool: ToolPermission) -> ToolPermissionDTO:
    definition = tool.definition
    limits = definition.limits
    return ToolPermissionDTO(
        name=definition.name,
        version=definition.version,
        description=definition.description,
        definition_sha256=definition.sha256,
        limits=ToolLimitsDTO(records=limits.records, bytes=limits.bytes, seconds=limits.seconds),
        state="allowed" if tool.denied is None else "denied",
        denied_reason=tool.denied,
    )


def _event_dto(event: AuditEvent) -> AuditEventDTO:
    return AuditEventDTO(
        audit_id=event.audit_id,
        created_at=event.created_at,
        actor_id=event.actor_id,
        action=event.action.value,
        resource_ref=event.resource_ref,
        outcome=event.outcome,
        reason=None,
        correlation_id=event.correlation_id,
    )


@router.get(
    "/{run_id}/permissions", response_model=RunPermissionsDTO, responses=problem_responses(401, 404)
)
def read_run_permissions(run_id: str, request: Request, response: Response) -> RunPermissionsDTO:
    """Return what the tools and the caller may do in one run. It changes nothing."""
    actor = resolve_actor(request)
    use_case: ReadRunPermissionsUseCase = request.app.state.read_run_permissions_use_case
    found = use_case.execute(actor, run_id)
    response.headers["Cache-Control"] = "private, no-store"
    return RunPermissionsDTO(
        run_id=found.run.run_id,
        case_id=found.run.case_id,
        observed_at=found.observed_at,
        roles=sorted(found.roles),
        tools=[_tool_dto(tool) for tool in found.tools],
        human_only=list(found.human_only),
        always_blocked=list(found.always_blocked),
    )


@router.get(
    "/{run_id}/audit-events",
    response_model=RunAuditDTO,
    responses=problem_responses(401, 404, 502),
    openapi_extra=DOMAIN_VALIDATION,
)
def list_run_audit_events(
    run_id: str,
    request: Request,
    response: Response,
    action: Annotated[str | None, Query(pattern=r"^[A-Za-z0-9_.-]{1,64}$")] = None,
    outcome: AuditOutcome | None = None,
    after: Annotated[str | None, Query(min_length=1, max_length=256)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> RunAuditDTO:
    """List who read what in one run. This read is recorded too."""
    actor = resolve_actor(request)
    get_run: GetRunUseCase = request.app.state.get_run_use_case
    run, case = get_run.execute(actor, run_id)
    position = None if after is None else decode_audit_cursor(after)
    open_reads: OpenDocumentReads = request.app.state.open_document_reads
    page = open_reads().run_audit.execute(
        actor, run, case, AuditFilter(action, outcome), position, limit
    )
    response.headers["Cache-Control"] = "private, no-store"
    return RunAuditDTO(
        run_id=run.run_id,
        items=[_event_dto(event) for event in page.items],
        next_after=None if page.next_after is None else encode_audit_cursor(page.next_after),
    )
