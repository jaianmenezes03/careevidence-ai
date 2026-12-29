"""Sanitized structlog configuration with correlation-ID propagation."""

from __future__ import annotations

import logging
from collections.abc import MutableMapping
from contextvars import ContextVar
from typing import Any

import structlog

from careevidence.security.redaction import redact_value

_CORRELATION_ID: ContextVar[str] = ContextVar("careevidence_correlation_id", default="-")


def set_correlation_id(value: str) -> None:
    _CORRELATION_ID.set(value)


def get_correlation_id() -> str:
    return _CORRELATION_ID.get()


def _inject_correlation_id(
    _logger: Any,
    _method_name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    event_dict.setdefault("correlation_id", get_correlation_id())
    return event_dict


def _redact_event_dict(
    _logger: Any,
    _method_name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    redacted: dict[str, Any] = redact_value(dict(event_dict))
    return redacted


def silence_http_client_logs() -> None:
    """Turn off the HTTP library's own logs, which print URLs outside our redaction."""
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.CRITICAL + 1)


class _RedactedForwarder(logging.Handler):
    """Send standard log records through structlog, with the error type and no traceback."""

    def emit(self, record: logging.LogRecord) -> None:
        error = record.exc_info[1] if record.exc_info else None
        get_logger(record.name).log(
            record.levelno,
            "library_log",
            source=record.name,
            message=record.getMessage(),
            error_type=type(error).__name__ if error else None,
        )


def route_temporal_logs() -> None:
    """Redact the Temporal SDK logs, which print whole exceptions through standard logging."""
    logger = logging.getLogger("temporalio")
    logger.handlers = [_RedactedForwarder()]
    logger.propagate = False


def configure_logging(*, level: str = "INFO", json_logs: bool = True) -> None:
    """Configure stdlib + structlog with automatic PII/secret redaction."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(level=numeric_level, format="%(message)s")
    silence_http_client_logs()

    renderer: structlog.types.Processor = (
        structlog.processors.JSONRenderer() if json_logs else structlog.dev.ConsoleRenderer()
    )

    structlog.configure(
        processors=[
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.add_log_level,
            _inject_correlation_id,
            _redact_event_dict,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        cache_logger_on_first_use=False,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger
