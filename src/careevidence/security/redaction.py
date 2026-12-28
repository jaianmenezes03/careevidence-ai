"""Deterministic redaction and secret-pattern detection for logs and telemetry."""

from __future__ import annotations

import re
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from datetime import date
from enum import Enum
from pathlib import PurePath
from typing import Any
from uuid import UUID

_REDACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_SSN]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    (re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._\-]{12,}\b"), r"\1[REDACTED_TOKEN]"),
    (re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
)

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{36}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
)


def redact_sensitive_text(text: str) -> str:
    """Replace common PII/credential patterns before telemetry or log export."""
    redacted = text
    for pattern, replacement in _REDACTION_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


# Compared without case, underscores or hyphens, so X-Api-Key and birth_date also match.
_SENSITIVE_KEYS = frozenset(
    {
        "accesstoken",
        "address",
        "apikey",
        "authorization",
        "birthdate",
        "conclusion",
        "cookie",
        "data",
        "div",
        "family",
        "given",
        "password",
        "patientname",
        "refreshtoken",
        "secret",
        "setcookie",
        "telecom",
        "token",
        "xapikey",
    }
)
_MAX_DEPTH = 8


def _is_sensitive_key(key: object) -> bool:
    return str(key).lower().replace("_", "").replace("-", "") in _SENSITIVE_KEYS


def redact_value(value: Any, *, _depth: int = 0) -> Any:
    """Return a log-safe copy of any value, following containers at every level.

    FHIR resources are dropped whole. Objects of unknown types are replaced by their type
    name, because their text form could expose patient data.
    """
    if value is None or (isinstance(value, bool | int | float) and not isinstance(value, Enum)):
        return value
    if isinstance(value, str) and not isinstance(value, Enum):
        return redact_sensitive_text(value)
    if _depth >= _MAX_DEPTH:
        return "[TRUNCATED]"
    if isinstance(value, Mapping):
        if "resourceType" in value:
            return "[REDACTED_FHIR]"
        return {
            redact_sensitive_text(str(key)): (
                "[REDACTED]" if _is_sensitive_key(key) else redact_value(item, _depth=_depth + 1)
            )
            for key, item in value.items()
        }
    if isinstance(value, list | tuple | AbstractSet):
        return [redact_value(item, _depth=_depth + 1) for item in value]
    if isinstance(value, bytes | bytearray):
        return "[BYTES]"
    if isinstance(value, Enum):
        return redact_value(value.value, _depth=_depth + 1)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, UUID | PurePath):
        return redact_sensitive_text(str(value))
    if isinstance(value, BaseException):
        return redact_sensitive_text(f"{type(value).__name__}: {value}")
    return f"[OBJECT {type(value).__name__}]"


def contains_secret_pattern(text: str) -> bool:
    """Return True if text matches a known credential/secret pattern."""
    return any(pattern.search(text) is not None for pattern in _SECRET_PATTERNS)
