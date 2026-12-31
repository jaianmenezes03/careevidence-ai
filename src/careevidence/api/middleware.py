"""Correlation ID middleware and RFC 9457 Problem Details error translation."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from careevidence.api.problems import PROBLEM_MEDIA_TYPE, ProblemDetails
from careevidence.domain.errors import (
    AuthorizationError,
    CareEvidenceError,
    IdempotencyConflictError,
    NotFoundError,
    UpstreamError,
    ValidationError,
)
from careevidence.telemetry.logging import get_correlation_id, set_correlation_id


async def correlation_id_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Attach or propagate X-Request-ID and expose it to structured logs."""
    incoming = request.headers.get("x-request-id", "").strip()
    correlation_id = incoming if incoming and len(incoming) <= 64 else f"req_{uuid4().hex[:16]}"
    set_correlation_id(correlation_id)
    response = await call_next(request)
    response.headers["X-Request-ID"] = correlation_id
    return response


def _problem_response(
    *,
    status_code: int,
    title: str,
    detail: str,
    error_type: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        headers=headers,
        media_type=PROBLEM_MEDIA_TYPE,
        content=ProblemDetails(
            type=f"https://careevidence.local/problems/{error_type}",
            title=title,
            status=status_code,
            detail=detail,
            trace_id=get_correlation_id(),
        ).model_dump(),
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register sanitized RFC 9457 exception handlers (never leak stack traces or PHI)."""

    @app.exception_handler(AuthorizationError)
    async def _handle_auth(_request: Request, exc: AuthorizationError) -> JSONResponse:
        return _problem_response(
            status_code=401,
            title="Unauthorized",
            detail=exc.message,
            error_type=exc.code,
            headers={"WWW-Authenticate": "Bearer"},
        )

    @app.exception_handler(NotFoundError)
    async def _handle_not_found(_request: Request, exc: NotFoundError) -> JSONResponse:
        return _problem_response(
            status_code=404,
            title="Not Found",
            detail=exc.message,
            error_type=exc.code,
        )

    @app.exception_handler(IdempotencyConflictError)
    async def _handle_conflict(_request: Request, exc: IdempotencyConflictError) -> JSONResponse:
        return _problem_response(
            status_code=409,
            title="Conflict",
            detail=exc.message,
            error_type=exc.code,
        )

    @app.exception_handler(ValidationError)
    async def _handle_validation(_request: Request, exc: ValidationError) -> JSONResponse:
        return _problem_response(
            status_code=422,
            title="Unprocessable Entity",
            detail=exc.message,
            error_type=exc.code,
        )

    @app.exception_handler(UpstreamError)
    async def _handle_upstream(_request: Request, exc: UpstreamError) -> JSONResponse:
        return _problem_response(
            status_code=502,
            title="Bad Gateway",
            detail=exc.message,
            error_type=exc.code,
        )

    @app.exception_handler(CareEvidenceError)
    async def _handle_domain(_request: Request, exc: CareEvidenceError) -> JSONResponse:
        return _problem_response(
            status_code=400,
            title="Application Error",
            detail=exc.message,
            error_type=exc.code,
        )
