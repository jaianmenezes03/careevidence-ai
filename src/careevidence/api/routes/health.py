"""Liveness and readiness routes."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from careevidence.application.health import CheckHealthUseCase

router = APIRouter(tags=["health"])


class LivenessResponse(BaseModel):
    status: str


class ReadinessResponse(BaseModel):
    status: str
    profile: str
    checks: dict[str, bool]


@router.get("/healthz", response_model=LivenessResponse)
def healthz() -> LivenessResponse:
    """Process liveness probe."""
    return LivenessResponse(status="ok")


@router.get("/readyz", response_model=ReadinessResponse)
def readyz(request: Request) -> JSONResponse:
    """Dependency readiness probe."""
    use_case: CheckHealthUseCase = request.app.state.check_health_use_case
    report = use_case.execute()
    payload = ReadinessResponse(
        status=report.status,
        profile=report.profile,
        checks=report.checks,
    )
    return JSONResponse(
        status_code=200 if report.is_ready else 503,
        content=payload.model_dump(),
    )
