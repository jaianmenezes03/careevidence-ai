"""Versioned v1 case and run endpoints (H0 vertical slice)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query, Request, Response, status
from pydantic import BaseModel, Field

from careevidence.api.cursor import decode_cursor, encode_cursor
from careevidence.api.document_reads import OpenDocumentReads
from careevidence.api.identity import resolve_actor
from careevidence.api.problems import DOMAIN_VALIDATION, problem_responses
from careevidence.application.cases import (
    CreateRunInput,
    CreateRunUseCase,
    GetCaseUseCase,
)
from careevidence.application.run_options import ReadRunOptionsUseCase
from careevidence.application.worklist import (
    CaseWork,
    GetCaseWorkUseCase,
    ListWorklistUseCase,
    Order,
    Queue,
    RequirementCounts,
    SortField,
    WorklistQuery,
)
from careevidence.domain.entities import CaseRun, RequirementStatus, RunStatus
from careevidence.domain.evidence import EvidenceRef, FhirLocator, PageLocator
from careevidence.telemetry.logging import get_correlation_id

router = APIRouter(prefix="/v1/cases", tags=["cases"])


class RequirementCountsDTO(BaseModel):
    present: int
    missing: int
    contradictory: int
    unverified: int


class CaseDTO(BaseModel):
    """``requirements`` and ``draft_run_id`` are null until a run has a draft, never zero.

    ``document_count`` is about the patient, so two cases of one patient have the same number.
    ``request_title`` is null when no record names the requested service.
    """

    case_id: str
    tenant_id: str
    patient_id: str
    service_request_ref: str
    policy_family: str
    request_title: str | None
    created_at: datetime
    latest_run_id: str | None
    run_status: RunStatus | None
    requirements: RequirementCountsDTO | None
    document_count: int
    draft_run_id: str | None
    updated_at: datetime


class QueueTotalsDTO(BaseModel):
    all: int
    needs_run: int
    running: int
    needs_evidence: int
    awaiting_review: int
    closed: int


class CaseListResponse(BaseModel):
    """One page. ``count`` is its number of items. ``next_after`` is null on the last one.

    ``totals`` follow only the policy filter, and ``policy_families`` follow no filter.
    """

    items: list[CaseDTO]
    count: int
    next_after: str | None
    totals: QueueTotalsDTO
    policy_families: list[str]


class CaseEvidenceItem(BaseModel):
    """Enough to open a citation with ``GET /v1/evidence/{evidence_id}``. It has no quote."""

    evidence_id: str
    kind: Literal["page", "fhir", "policy"]
    source_id: str
    source_version: str


class CaseEvidenceResponse(BaseModel):
    """Citations of the patient of the case, in ID order.

    A run does not link them to the case yet. ``next_after`` is null on the last page.
    """

    case_id: str
    items: list[CaseEvidenceItem]
    next_after: str | None


class PolicyOptionDTO(BaseModel):
    """``revision`` is null when no revision of the policy is in force at ``as_of``."""

    policy_id: str
    title: str
    revision: str | None


class RunOptionsResponse(BaseModel):
    """Values that a new run of the case may use. ``as_of`` is the time of the server."""

    case_id: str
    as_of: datetime
    policies: list[PolicyOptionDTO]
    configurations: list[str]


class CreateRunRequest(BaseModel):
    policy_id: str = Field(min_length=1, max_length=128)
    as_of: datetime
    configuration_id: str = Field(min_length=1, max_length=128)


class RunAcceptedResponse(BaseModel):
    run_id: str
    case_id: str
    status: str
    policy_id: str
    as_of: datetime
    configuration_id: str
    draft_revision: int
    trace_id: str
    warnings: list[str]


def _to_counts(counts: RequirementCounts) -> RequirementCountsDTO:
    return RequirementCountsDTO(
        present=counts.get(RequirementStatus.PRESENT, 0),
        missing=counts.get(RequirementStatus.MISSING, 0),
        contradictory=counts.get(RequirementStatus.CONTRADICTORY, 0),
        unverified=counts.get(RequirementStatus.UNVERIFIED, 0),
    )


def _to_case_dto(work: CaseWork) -> CaseDTO:
    case, latest, draft = work.case, work.latest_run, work.draft_run
    return CaseDTO(
        case_id=case.case_id,
        tenant_id=case.tenant_id,
        patient_id=case.patient_id,
        service_request_ref=case.service_request_ref,
        policy_family=case.policy_family,
        request_title=case.request_title,
        created_at=case.created_at,
        latest_run_id=None if latest is None else latest.run_id,
        run_status=None if latest is None else latest.status,
        requirements=None if work.requirements is None else _to_counts(work.requirements),
        document_count=case.document_count,
        draft_run_id=None if draft is None else draft.run_id,
        updated_at=work.updated_at,
    )


def _to_run_dto(run: CaseRun) -> RunAcceptedResponse:
    return RunAcceptedResponse(
        run_id=run.run_id,
        case_id=run.case_id,
        status=run.status.value,
        policy_id=run.policy_id,
        as_of=run.as_of,
        configuration_id=run.configuration_id,
        draft_revision=run.draft_revision,
        trace_id=get_correlation_id(),
        warnings=["Synthetic documentation workflow; human review required."],
    )


@router.get(
    "",
    response_model=CaseListResponse,
    responses=problem_responses(401),
    openapi_extra=DOMAIN_VALIDATION,
)
def list_cases(
    request: Request,
    queue: Queue | None = None,
    policy_family: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
    sort: SortField = SortField.UPDATED_AT,
    order: Literal["asc", "desc"] = "desc",
    after: Annotated[str | None, Query(min_length=1, max_length=512)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> CaseListResponse:
    """List synthetic cases authorized for the caller, with the work left on each one.

    ``after`` takes the ``next_after`` of the page before, with the same sort and order. By
    ``updated_at``, a case whose run starts between two pages moves to its new place, and the
    next pages can miss it. By ``created_at`` a case never moves.
    """
    actor = resolve_actor(request)
    use_case: ListWorklistUseCase = request.app.state.list_worklist_use_case
    chosen = Order(sort, descending=order == "desc")
    position = None if after is None else decode_cursor(chosen, after)
    found = use_case.execute(actor, WorklistQuery(queue, policy_family, chosen, position, limit))
    last = found.next_after
    totals = {name.value: found.totals.get(name, 0) for name in Queue}
    return CaseListResponse(
        items=[_to_case_dto(work) for work in found.items],
        count=len(found.items),
        next_after=None if last is None else encode_cursor(chosen, last),
        totals=QueueTotalsDTO(all=sum(totals.values()), **totals),
        policy_families=list(found.policy_families),
    )


@router.get("/{case_id}", response_model=CaseDTO, responses=problem_responses(401, 404))
def get_case(case_id: str, request: Request) -> CaseDTO:
    """Return authorized case context and metadata."""
    actor = resolve_actor(request)
    use_case: GetCaseWorkUseCase = request.app.state.get_case_work_use_case
    return _to_case_dto(use_case.execute(actor, case_id))


def _to_item(evidence: EvidenceRef) -> CaseEvidenceItem:
    kind: Literal["page", "fhir", "policy"] = "policy"
    if isinstance(evidence.locator, PageLocator):
        kind = "page"
    elif isinstance(evidence.locator, FhirLocator):
        kind = "fhir"
    return CaseEvidenceItem(
        evidence_id=evidence.evidence_id,
        kind=kind,
        source_id=evidence.source_id,
        source_version=evidence.source_version,
    )


@router.get(
    "/{case_id}/evidence",
    response_model=CaseEvidenceResponse,
    responses=problem_responses(401, 404, 502),
)
def list_case_evidence(
    case_id: str,
    request: Request,
    response: Response,
    after: Annotated[str | None, Query(pattern=r"^ev_[0-9a-f]{40}$")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> CaseEvidenceResponse:
    """List the stored citations of the patient of the case."""
    actor = resolve_actor(request)
    use_case: GetCaseUseCase = request.app.state.get_case_use_case
    case = use_case.execute(actor, case_id)
    open_reads: OpenDocumentReads = request.app.state.open_document_reads
    page = open_reads().case_evidence.execute(actor, case, after, limit)
    response.headers["Cache-Control"] = "private, no-store"
    return CaseEvidenceResponse(
        case_id=case.case_id,
        items=[_to_item(evidence) for evidence in page.items],
        next_after=page.items[-1].evidence_id if page.has_more else None,
    )


@router.get(
    "/{case_id}/run-options",
    response_model=RunOptionsResponse,
    responses=problem_responses(401, 404, 502),
)
def read_run_options(case_id: str, request: Request) -> RunOptionsResponse:
    """Return what a person may choose when starting a run of the case. It starts nothing."""
    actor = resolve_actor(request)
    use_case: ReadRunOptionsUseCase = request.app.state.read_run_options_use_case
    options = use_case.execute(actor, case_id)
    return RunOptionsResponse(
        case_id=options.case_id,
        as_of=options.as_of,
        policies=[
            PolicyOptionDTO(policy_id=p.policy_id, title=p.title, revision=p.revision)
            for p in options.policies
        ],
        configurations=list(options.configurations),
    )


@router.post(
    "/{case_id}/runs",
    response_model=RunAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses=problem_responses(401, 404, 409),
    openapi_extra=DOMAIN_VALIDATION,
)
def create_run(
    case_id: str,
    body: CreateRunRequest,
    request: Request,
    idempotency_key: str = Header(default="", alias="Idempotency-Key"),
) -> RunAcceptedResponse:
    """Create a queued, version-pinned case run with idempotency semantics."""
    actor = resolve_actor(request)
    use_case: CreateRunUseCase = request.app.state.create_run_use_case
    run = use_case.execute(
        actor,
        CreateRunInput(
            case_id=case_id,
            policy_id=body.policy_id,
            as_of=body.as_of,
            configuration_id=body.configuration_id,
            idempotency_key=idempotency_key,
        ),
    )
    return _to_run_dto(run)
