"""Opaque cursors of sorted lists. They are only positions, so they never grant access."""

from __future__ import annotations

import base64
import json
import re
from datetime import datetime
from typing import Any

from careevidence.application.worklist import Order, Position
from careevidence.domain.audit import AuditPosition
from careevidence.domain.errors import ValidationError

_AUDIT = "audit"


def encode_cursor(order: Order, position: Position) -> str:
    return _encode([order.sort.value, order.descending, position.at.isoformat(), position.case_id])


def decode_cursor(order: Order, cursor: str) -> Position:
    """Read a cursor of the same order. Any other text is refused, never ignored."""
    try:
        sort, descending, at, case_id = _decode(cursor)
        if [sort, descending] != [order.sort.value, order.descending]:
            raise ValueError("another order")
        return Position(*_position(at, case_id))
    except (RecursionError, TypeError, ValueError):
        raise ValidationError("The cursor does not belong to this list and order.") from None


def encode_audit_cursor(position: AuditPosition) -> str:
    return _encode([_AUDIT, position.at.isoformat(), position.audit_id])


def decode_audit_cursor(cursor: str) -> AuditPosition:
    """Read a cursor of an audit list. The run comes from the address, never from here."""
    try:
        kind, at, audit_id = _decode(cursor)
        if kind != _AUDIT or not re.fullmatch(r"aud_[0-9a-f]{32}", audit_id):
            raise ValueError("another list")
        return AuditPosition(*_position(at, audit_id))
    except (RecursionError, TypeError, ValueError):
        raise ValidationError("The cursor does not belong to this list.") from None


def _encode(material: list[object]) -> str:
    text = json.dumps(material, separators=(",", ":"))
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def _decode(cursor: str) -> Any:
    padded = cursor + "=" * (-len(cursor) % 4)
    return json.loads(base64.b64decode(padded, altchars=b"-_", validate=True))


def _position(at: str, item_id: object) -> tuple[datetime, str]:
    moment = datetime.fromisoformat(at)
    if moment.utcoffset() is None or not isinstance(item_id, str):
        raise ValueError("not a position")
    return moment, item_id
