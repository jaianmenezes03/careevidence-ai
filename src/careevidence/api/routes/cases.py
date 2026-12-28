"""Versioned v1 case and run endpoints (H0 vertical slice)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Header, Request, status
from pydantic import BaseModel, Field

from careevidence.adapters.config import Settings
from careevidence.api.problems import DOMAIN_VALIDATION, problem_responses
from careevidence.application.cases import (
    CreateRunInput,
    CreateRunUseCase,
    GetCaseUseCase,
    ListCasesUseCase,
)
from careevidence.domain.entities import ActorContext, CaseRun, SyntheticCase
from careevidence.security.auth import parse_dev_identity_headers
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


def _resolve_actor(request: Request) -> ActorContext:
    settings: Settings = request.app.state.settings
    return parse_dev_identity_headers(
        request.headers,
        dev_identity_enabled=settings.enable_dev_identity,
    )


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
    actor = _resolve_actor(request)
    use_case: ListCasesUseCase = request.app.state.list_cases_use_case
    cases = use_case.execute(actor)
    return CaseListResponse(items=[_to_case_dto(c) for c in cases], count=len(cases))


@router.get("/{case_id}", response_model=CaseDTO, responses=problem_responses(401, 404))
def get_case(case_id: str, request: Request) -> CaseDTO:
    """Return authorized case context and metadata."""
    actor = _resolve_actor(request)
    use_case: GetCaseUseCase = request.app.state.get_case_use_case
    return _to_case_dto(use_case.execute(actor, case_id))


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
    actor = _resolve_actor(request)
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
