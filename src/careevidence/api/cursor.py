"""Opaque cursor of a sorted list. It is only a position, so it never grants access."""

from __future__ import annotations

import base64
import json
from datetime import datetime

from careevidence.application.worklist import Order, Position
from careevidence.domain.errors import ValidationError


def encode_cursor(order: Order, position: Position) -> str:
    material = [order.sort.value, order.descending, position.at.isoformat(), position.case_id]
    text = json.dumps(material, separators=(",", ":"))
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def decode_cursor(order: Order, cursor: str) -> Position:
    """Read a cursor of the same order. Any other text is refused, never ignored."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        text = base64.b64decode(padded, altchars=b"-_", validate=True)
        sort, descending, at, case_id = json.loads(text)
        if [sort, descending] != [order.sort.value, order.descending]:
            raise ValueError("another order")
        moment = datetime.fromisoformat(at)
        if moment.utcoffset() is None or not isinstance(case_id, str):
            raise ValueError("not a position")
    except (RecursionError, TypeError, ValueError):
        raise ValidationError("The cursor does not belong to this list and order.") from None
    return Position(moment, case_id)
