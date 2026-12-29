"""Table rules that do not trust the parser: header rows and doubtful units (ADR-025)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from careevidence.domain.documents import NormalizedBox, TableCell

# Units of the synthetic corpus, plus the one in the parser recordings.
KNOWN_UNITS = frozenset(
    {"%", "10*3/uL", "10*6/uL", "g/dL", "mg/dL", "mmol/L", "{nominal}", "{score}"}
)
_UNIT_HEADERS = frozenset({"unit", "units", "measure"})


@dataclass(frozen=True, slots=True)
class RawCell:
    """One cell as the parser reported it, with its box already converted."""

    row: int
    column: int
    text: str = field(repr=False)
    box: NormalizedBox
    confidence: float | None
    flagged_header: bool


def build_cells(cells: Sequence[RawCell]) -> tuple[TableCell, ...]:
    """Order the cells, find the header and mark doubtful units. Text is never changed."""
    has_header = _first_row_is_header(cells)
    unit_columns = _unit_columns(cells, has_header)
    built = []
    for cell in sorted(cells, key=lambda c: (c.row, c.column)):
        is_header = has_header and cell.row == 0
        doubtful = (
            not is_header and cell.column in unit_columns and cell.text.strip() not in KNOWN_UNITS
        )
        # Unknown confidence already means "needs review", whatever the OCR score was.
        confidence = None if doubtful else cell.confidence
        built.append(TableCell(cell.row, cell.column, cell.text, cell.box, confidence, is_header))
    return tuple(built)


def _has_digit(text: str) -> bool:
    return any(character.isdigit() for character in text)


def _first_row_is_header(cells: Sequence[RawCell]) -> bool:
    """The parser flag was missing on a digital page, so numbers below a row of words count too.

    A first row with numbers is data even when flagged: as a header it could not be cited.
    """
    first = [cell for cell in cells if cell.row == 0]
    if not first or any(_has_digit(cell.text) for cell in first):
        return False
    return any(cell.flagged_header for cell in first) or any(
        _has_digit(cell.text) for cell in cells if cell.row > 0
    )


def _unit_columns(cells: Sequence[RawCell], has_header: bool) -> frozenset[int]:
    """A column holds units when its header says so or when any of its cells is a known unit."""
    return frozenset(
        cell.column
        for cell in cells
        if cell.text.strip() in KNOWN_UNITS
        or (has_header and cell.row == 0 and cell.text.strip().lower() in _UNIT_HEADERS)
    )
