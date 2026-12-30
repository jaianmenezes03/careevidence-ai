"""Versioned v1 case and run endpoints (H0 vertical slice)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query, Request, Response, status
from pydantic import BaseModel, Field

from careevidence.api.document_reads import OpenDocumentReads
from careevidence.api.identity import resolve_actor
from careevidence.api.problems import DOMAIN_VALIDATION, problem_responses
from careevidence.application.cases import (
    CreateRunInput,
    CreateRunUseCase,
    GetCaseUseCase,
    ListCasesUseCase,
)
from careevidence.domain.entities import CaseRun, SyntheticCase
from careevidence.domain.evidence import EvidenceRef, FhirLocator, PageLocator
from careevidence.telemetry.logging import get_correlation_id

router = APIRouter(prefix="/v1/cases", tags=["cases"])


class CaseDTO(BaseModel):
    case_id: str
    tenant_id: str
    patient_id: str
    service_request_ref: str
    policy_family: str
    created_at: datetime


class CaseListResponse(BaseModel):
    items: list[CaseDTO]
    count: int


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


def _to_case_dto(case: SyntheticCase) -> CaseDTO:
    return CaseDTO(
        case_id=case.case_id,
        tenant_id=case.tenant_id,
        patient_id=case.patient_id,
        service_request_ref=case.service_request_ref,
        policy_family=case.policy_family,
        created_at=case.created_at,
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


@router.get("", response_model=CaseListResponse, responses=problem_responses(401))
def list_cases(request: Request) -> CaseListResponse:
    """List synthetic cases authorized for the caller."""
    actor = resolve_actor(request)
    use_case: ListCasesUseCase = request.app.state.list_cases_use_case
    cases = use_case.execute(actor)
    return CaseListResponse(items=[_to_case_dto(c) for c in cases], count=len(cases))


@router.get("/{case_id}", response_model=CaseDTO, responses=problem_responses(401, 404))
def get_case(case_id: str, request: Request) -> CaseDTO:
    """Return authorized case context and metadata."""
    actor = resolve_actor(request)
    use_case: GetCaseUseCase = request.app.state.get_case_use_case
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
