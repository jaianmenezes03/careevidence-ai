"""Compare what the parser read with the truth of a page. Pure functions, without any file.

The parser returns blocks of text and table cells. It does not name fields. So a field is looked
for in the blocks that cover its place on the page, and three things can happen: the value is
there (right), something close to it is there (wrong), or neither (lost). Text that the parser
invents elsewhere is not counted, so the precision of the fields is an upper bound.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from enum import StrEnum
from typing import Any

from careevidence.domain.documents import (
    BlockKind,
    DocumentBlock,
    NormalizedBox,
    ParsedDocument,
    TableCell,
)

# Below this similarity, the text at the place of a field is not a reading of it.
CLOSE = 0.5
VALUE_COLUMN, UNIT_COLUMN = 1, 2  # In every table of the H2 fixtures.


class Outcome(StrEnum):
    RIGHT = "right"
    WRONG = "wrong"
    LOST = "lost"


@dataclass(frozen=True, slots=True)
class FieldReading:
    """One field. ``exact`` keeps the case, and ``without_spaces`` forgives a lost space."""

    name: str
    expected: str
    read: str | None
    outcome: Outcome
    exact: bool
    without_spaces: bool


@dataclass(frozen=True, slots=True)
class CellReading:
    page: int
    row: int
    column: int
    is_header: bool
    expected: str
    read: str | None
    place: tuple[str, int] | None  # the table and the row where the parser put it

    @property
    def outcome(self) -> Outcome:
        if self.read is None:
            return Outcome.LOST
        return Outcome.RIGHT if self.read == self.expected else Outcome.WRONG


@dataclass(frozen=True, slots=True)
class PageScore:
    """What one file gave. ``found_cells`` counts every cell with text that the parser returned."""

    fields: tuple[FieldReading, ...]
    cells: tuple[CellReading, ...]
    found_cells: int


@dataclass(frozen=True, slots=True)
class Share:
    right: int
    total: int

    @property
    def value(self) -> float | None:
        return self.right / self.total if self.total else None


@dataclass(frozen=True, slots=True)
class F1:
    right: int
    found: int
    expected: int

    @property
    def value(self) -> float | None:
        total = self.found + self.expected
        return 2 * self.right / total if total else None


def one_spaced(text: str) -> str:
    return " ".join(text.split())


def normalized(text: str) -> str:
    """Forgive case, Unicode form and the width of a space, but never a missing space."""
    return one_spaced(unicodedata.normalize("NFKC", text).casefold())


def score_document(truth: Mapping[str, Any], parsed: ParsedDocument | None) -> PageScore:
    """Score one file. Without an answer of the parser, everything is lost."""
    blocks = parsed.blocks if parsed is not None else ()
    fields = tuple(_read_field(field, blocks) for field in truth["fields"])
    cells = tuple(_read_cell(cell, blocks) for cell in truth["cells"])
    found = sum(bool(cell.text.strip()) for block in blocks for cell in block.cells)
    return PageScore(fields, cells, found)


def field_f1(readings: Iterable[FieldReading]) -> dict[str, F1]:
    """One score for each field name. A wrong reading costs both precision and recall."""
    held: dict[str, list[Outcome]] = defaultdict(list)
    for reading in readings:
        held[reading.name].append(reading.outcome)
    return {
        name: F1(
            right=outcomes.count(Outcome.RIGHT),
            found=len(outcomes) - outcomes.count(Outcome.LOST),
            expected=len(outcomes),
        )
        for name, outcomes in sorted(held.items())
    }


def macro_f1(scores: Mapping[str, F1]) -> float | None:
    values = [score.value for score in scores.values() if score.value is not None]
    return sum(values) / len(values) if values else None


def cell_f1(scores: Sequence[PageScore]) -> F1:
    cells = [cell for score in scores for cell in score.cells]
    right = sum(cell.outcome is Outcome.RIGHT for cell in cells)
    # A file without a table can still have cells that the parser invented.
    return F1(right, sum(score.found_cells for score in scores), len(cells))


def value_unit_pairs(scores: Sequence[PageScore]) -> Share:
    """Count the rows where the number and its unit are exact and stay in the same row."""
    right = total = 0
    for score in scores:
        rows: dict[tuple[int, int], dict[int, CellReading]] = defaultdict(dict)
        for cell in score.cells:
            if not cell.is_header:
                rows[cell.page, cell.row][cell.column] = cell
        for row in rows.values():
            value, unit = row[VALUE_COLUMN], row[UNIT_COLUMN]
            total += 1
            right += (
                value.outcome is Outcome.RIGHT
                and unit.outcome is Outcome.RIGHT
                and value.place == unit.place
            )
    return Share(right, total)


def _covers(box: NormalizedBox, place: Sequence[float]) -> bool:
    """Whether a box of the parser holds the center of a box of the truth."""
    x, y = (place[0] + place[2]) / 2, (place[1] + place[3]) / 2
    return box.x0 <= x <= box.x1 and box.y0 <= y <= box.y1


def _area(box: NormalizedBox) -> float:
    return (box.x1 - box.x0) * (box.y1 - box.y0)


def _text_at(blocks: Iterable[DocumentBlock], page: int, place: Sequence[float]) -> str | None:
    """The text of the smallest block or cell at a place."""
    found: list[tuple[float, str]] = []
    for block in blocks:
        if block.page != page or not _covers(block.box, place):
            continue
        parts = block.cells if block.kind is BlockKind.TABLE else (block,)
        found += [(_area(p.box), p.text) for p in parts if _covers(p.box, place) and p.text]
    return min(found)[1] if found else None


def _read_field(field: Mapping[str, Any], blocks: Sequence[DocumentBlock]) -> FieldReading:
    expected = one_spaced(field["text"])
    texts: list[str] = []
    for box in field["boxes"]:  # a value that wraps has one box for each line
        text = _text_at(blocks, box["page"], box["box"])
        if text is not None and text not in texts:
            texts.append(text)
    text = one_spaced(" ".join(texts))
    exact = _holds(text, expected)
    without_spaces = _spaceless(expected) in _spaceless(text)
    if _holds(normalized(text), normalized(expected)):
        return FieldReading(field["name"], expected, expected, Outcome.RIGHT, exact, without_spaces)
    read = _closest(text, expected)
    outcome = Outcome.LOST if read is None else Outcome.WRONG
    return FieldReading(field["name"], expected, read, outcome, exact, without_spaces)


def _spaceless(text: str) -> str:
    return normalized(text).replace(" ", "")


def _holds(text: str, value: str) -> bool:
    """Whether the value is there as whole words."""
    return re.search(rf"(?<!\w){re.escape(value)}(?!\w)", text) is not None


def _closest(text: str, value: str) -> str | None:
    """The words that look most like a value, when they are close enough."""
    words, size = text.split(), len(value.split())
    windows = [
        " ".join(words[start : start + length])
        for length in range(1, size + 2)
        for start in range(len(words) - length + 1)
    ]
    wanted = normalized(value)
    ranked = [(SequenceMatcher(None, wanted, normalized(w), False).ratio(), w) for w in windows]
    best = max(ranked, key=lambda item: item[0], default=(0.0, ""))
    return best[1] if best[0] >= CLOSE else None


def _read_cell(cell: Mapping[str, Any], blocks: Sequence[DocumentBlock]) -> CellReading:
    found: list[tuple[float, str, TableCell]] = [
        (_area(candidate.box), block.block_id, candidate)
        for block in blocks
        if block.page == cell["page"]
        for candidate in block.cells
        if candidate.text.strip() and _covers(candidate.box, cell["box"])
    ]
    name, read = min(found, key=lambda item: item[0])[1:] if found else ("", None)
    return CellReading(
        page=cell["page"],
        row=cell["row"],
        column=cell["column"],
        is_header=cell["header"],
        expected=one_spaced(cell["text"]),
        read=None if read is None else one_spaced(read.text),
        place=None if read is None else (name, read.row),
    )
