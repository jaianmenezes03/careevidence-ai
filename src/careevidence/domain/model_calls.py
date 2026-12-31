"""Why a model call failed, and whether another attempt can help (ADR-011)."""

from __future__ import annotations

from enum import StrEnum

from careevidence.domain.errors import CareEvidenceError


class ModelFailure(StrEnum):
    """Safe to log and store: it never quotes the prompt, the answer or the provider."""

    REQUEST_REJECTED = "model_request_rejected"
    BUDGET_EXHAUSTED = "model_budget_exhausted"
    CONTENT_BLOCKED = "model_content_blocked"
    ACCESS_REFUSED = "model_access_refused"
    ROUTE_REFUSED = "model_route_refused"
    UNAVAILABLE = "model_unavailable"

    @property
    def retryable(self) -> bool:
        """Every other failure gives the same answer again, or needs a person."""
        return self is ModelFailure.UNAVAILABLE


class ModelCallError(CareEvidenceError):
    """Raised when a model call gives no answer that may be used."""

    def __init__(self, failure: ModelFailure) -> None:
        super().__init__(f"Model call failed: {failure}.", code=failure.value)
        self.failure = failure


# The type that the proxy gives to its own refusals, before any provider is called.
_PROXY_TYPES = {
    "budget_exceeded": ModelFailure.BUDGET_EXHAUSTED,
    "key_model_access_denied": ModelFailure.ACCESS_REFUSED,
}
_STATUSES = {
    401: ModelFailure.ACCESS_REFUSED,
    402: ModelFailure.BUDGET_EXHAUSTED,  # the provider account has no credit left
    403: ModelFailure.CONTENT_BLOCKED,  # moderation or a guardrail of the provider
    408: ModelFailure.UNAVAILABLE,
    429: ModelFailure.UNAVAILABLE,
}


def classify_failure(status: int, error_type: str | None = None) -> ModelFailure:
    """Name the failure of an HTTP error. An unknown client error is never retried."""
    if error_type in _PROXY_TYPES:
        return _PROXY_TYPES[error_type]
    if status in _STATUSES:
        return _STATUSES[status]
    return ModelFailure.UNAVAILABLE if status >= 500 else ModelFailure.REQUEST_REJECTED
