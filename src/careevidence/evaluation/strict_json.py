"""Read JSON without the freedoms of the standard parser."""

from __future__ import annotations

import json
from typing import NoReturn


def parse_strict(text: str | bytes) -> object:
    """Parse JSON, or raise ``ValueError``.

    Parsers disagree on which of two equal keys wins, and ``NaN`` is not JSON, so both are
    refused. Nesting too deep to read is refused in the same way.
    """
    try:
        return json.loads(text, object_pairs_hook=_unique_keys, parse_constant=_refuse_constant)
    except RecursionError:
        raise ValueError("nested too deep") from None


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("duplicate key")
    return record


def _refuse_constant(_name: str) -> NoReturn:
    raise ValueError("numbers must be finite")
