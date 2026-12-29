"""Domain exception hierarchy (sanitized for API translation)."""

from __future__ import annotations

from enum import StrEnum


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


class QuarantineReason(StrEnum):
    """Why a document was refused. Safe to log and store: it never quotes the document."""

    UNAPPROVED_SOURCE = "unapproved_source"
    TOO_LARGE = "too_large"
    CONTENT_MISMATCH = "content_mismatch"
    ARCHIVE = "archive"
    UNSUPPORTED_TYPE = "unsupported_type"
    MALFORMED = "malformed"
    ENCRYPTED = "encrypted"
    TOO_MANY_PAGES = "too_many_pages"
    PAGE_SIZE = "page_size"
    SCRIPT = "script"
    EXTERNAL_ACTION = "external_action"
    EMBEDDED_FILE = "embedded_file"
    UNSUPPORTED_FILTER = "unsupported_filter"
    DECODED_SIZE = "decoded_size"
    PARSER_TIMEOUT = "parser_timeout"
    PARSER_CRASHED = "parser_crashed"
    PARSER_OUTPUT_LIMIT = "parser_output_limit"
    PARSER_OUTPUT_INVALID = "parser_output_invalid"


class QuarantineError(CareEvidenceError):
    """Raised when a document must not go further. Retrying the same bytes does not help."""

    def __init__(self, reason: QuarantineReason) -> None:
        super().__init__(f"Document quarantined: {reason}.", code="document_quarantined")
        self.reason = reason


class ProcessingStoppedError(CareEvidenceError):
    """Raised when we stopped the work ourselves. It says nothing about the document."""

    def __init__(self) -> None:
        super().__init__("The processing was stopped.", code="processing_stopped")


class DeletionFuseError(CareEvidenceError):
    """Raised when a source listing lost so many documents that it is not believed."""

    def __init__(self) -> None:
        super().__init__(
            "The source listing is empty or lost too many documents. Nothing was withdrawn.",
            code="deletion_fuse",
        )
