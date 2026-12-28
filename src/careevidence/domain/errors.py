"""Domain exception hierarchy (sanitized for API translation)."""

from __future__ import annotations


class CareEvidenceError(Exception):
    """Base error for all CareEvidence domain and application failures."""

    def __init__(self, message: str, *, code: str = "careevidence_error") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class AuthorizationError(CareEvidenceError):
    """Raised when an actor is unauthenticated or lacks permission."""

    def __init__(self, message: str = "Unauthorized access.") -> None:
        super().__init__(message, code="unauthorized")


class NotFoundError(CareEvidenceError):
    """Raised when a resource does not exist or is hidden from the caller's scope."""

    def __init__(self, message: str = "Resource not found.") -> None:
        super().__init__(message, code="not_found")


class IdempotencyConflictError(CareEvidenceError):
    """Raised when an Idempotency-Key is reused with a different request payload."""

    def __init__(
        self,
        message: str = "Idempotency-Key was already used with a different request payload.",
    ) -> None:
        super().__init__(message, code="idempotency_conflict")


class UpstreamError(CareEvidenceError):
    """Base for failures of an external data source. Messages never carry its details."""


class UpstreamDataError(UpstreamError):
    """Raised when a data source returns records that are malformed or out of scope."""

    def __init__(self, message: str = "The data source returned an invalid record.") -> None:
        super().__init__(message, code="upstream_data_error")


class UpstreamUnavailableError(UpstreamError):
    """Raised when a data source cannot be reached or refuses to answer."""

    def __init__(self, message: str = "The data source is unavailable.") -> None:
        super().__init__(message, code="upstream_unavailable")


class ValidationError(CareEvidenceError):
    """Raised when a domain invariant or request constraint is violated."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="validation_error")
