"""Shared invariant checks for domain value objects."""

from __future__ import annotations

import re
from datetime import datetime

from careevidence.domain.errors import ValidationError

_DOMAIN_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")
_SHA256 = re.compile(r"[0-9a-f]{64}")


def require(condition: bool, message: str) -> None:
    """Raise a domain validation error unless the condition holds."""
    if not condition:
        raise ValidationError(message)


def require_aware(value: datetime, name: str) -> None:
    """Reject naive datetimes, which would make point-in-time comparisons ambiguous."""
    require(value.utcoffset() is not None, f"{name} must be timezone-aware.")


def require_domain_id(value: str) -> None:
    """Accept only opaque IDs that are safe inside object keys, URLs and FHIR mapping."""
    require(_DOMAIN_ID.fullmatch(value) is not None, "Invalid domain identifier.")


def require_sha256(value: str) -> None:
    require(_SHA256.fullmatch(value) is not None, "Invalid content hash.")
