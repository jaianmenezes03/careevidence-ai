"""RFC 9457 error body and its OpenAPI declaration."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

PROBLEM_MEDIA_TYPE = "application/problem+json"
PROBLEM_CONTENT: dict[str, Any] = {
    PROBLEM_MEDIA_TYPE: {"schema": {"$ref": "#/components/schemas/ProblemDetails"}}
}

_DESCRIPTIONS = {
    400: "The answer is over a server limit. It is never cut, so no data is returned.",
    401: "Identity is missing or invalid, or its role is not allowed.",
    404: "Not found, or not visible to the caller. Both give the same answer.",
    502: "A data source is unavailable, or its record failed a check. No data is returned.",
    409: "The idempotency key was already used with a different request.",
}


class ProblemDetails(BaseModel):
    """Sanitized error returned by every domain failure."""

    type: str
    title: str
    status: int
    detail: str
    trace_id: str


def problem_responses(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """Declare problem responses for a route."""
    return {s: {"description": _DESCRIPTIONS[s], "content": PROBLEM_CONTENT} for s in statuses}


# FastAPI answers a malformed body with its own 422. This adds the domain one next to it.
DOMAIN_VALIDATION: dict[str, Any] = {"responses": {"422": {"content": PROBLEM_CONTENT}}}
