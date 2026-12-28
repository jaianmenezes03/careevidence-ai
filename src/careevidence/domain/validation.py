"""Shared invariant checks for domain value objects."""

from __future__ import annotations

from datetime import datetime

from careevidence.domain.errors import ValidationError


def require(condition: bool, message: str) -> None:
    """Raise a domain validation error unless the condition holds."""
    if not condition:
        raise ValidationError(message)


def require_aware(value: datetime, name: str) -> None:
    """Reject naive datetimes, which would make point-in-time comparisons ambiguous."""
    require(value.utcoffset() is not None, f"{name} must be timezone-aware.")
