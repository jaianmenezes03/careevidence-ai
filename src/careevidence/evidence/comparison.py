"""Compare the text of two versions of one document. It never says which one is right."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from itertools import groupby

from careevidence.domain.documents import (
    BlockKind,
    DocumentBlock,
    NormalizedBox,
    ParsedDocument,
    TableCell,
)
from careevidence.domain.errors import CareEvidenceError

# The time grows with the product of both sizes, so the size is bounded.
MAX_PASSAGES = 2000


class ComparisonLimitError(CareEvidenceError):
    """Raised instead of a partial comparison, which could look like an agreement."""

    def __init__(self) -> None:
        super().__init__("The versions are too long to compare.", code="comparison_limit")


@dataclass(frozen=True, slots=True)
class Passage:
    """One text block or one table row, with its place on the page."""

    page: int
    box: NormalizedBox
    text: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class Change:
    """Passages that differ, in reading order. An empty side means added or removed.

    The passages of the two sides are not paired, because nothing says which one became which.
    """

    before: tuple[Passage, ...]
    after: tuple[Passage, ...]


@dataclass(frozen=True, slots=True)
class Comparison:
    """``unchanged`` counts the passages with the same text, wherever they are on the page."""

    changes: tuple[Change, ...]
    unchanged: int


def compare_documents(before: ParsedDocument, after: ParsedDocument) -> Comparison:
    """Compare exact text. A moved passage is a removal in one place and an addition in another."""
    old, new = _passages(before), _passages(after)
    if max(len(old), len(new)) > MAX_PASSAGES:
        raise ComparisonLimitError
    kept = _common([p.text for p in old], [p.text for p in new])
    changes: list[Change] = []
    old_start = new_start = 0
    for old_end, new_end in (*kept, (len(old), len(new))):
        if old_start < old_end or new_start < new_end:
            changes.append(Change(old[old_start:old_end], new[new_start:new_end]))
        old_start, new_start = old_end + 1, new_end + 1
    return Comparison(tuple(changes), len(kept))


def _common(old: Sequence[str], new: Sequence[str]) -> list[tuple[int, int]]:
    """Return the positions of a longest common subsequence, in order.

    ``difflib`` takes cubic time when a text repeats between texts that differ, so a file could
    be made to hold the API for a minute. This is the bit-parallel method of Hyyro (2004), with
    the same time for every pair of a given size. Bit ``i`` of a row is 0 when ``old[i]`` makes
    the common part longer.
    """
    places: dict[str, int] = {}
    for index, text in enumerate(old):
        places[text] = places.get(text, 0) | 1 << index
    full = (1 << len(old)) - 1
    rows = [full]
    for text in new:
        row = rows[-1]
        matched = row & places.get(text, 0)
        rows.append((row + matched | row - matched) & full)
    pairs: list[tuple[int, int]] = []
    i, j = len(old), len(new)
    while i and j:
        if rows[j] >> i - 1 & 1:
            i -= 1
        elif not rows[j - 1] >> i - 1 & 1:
            j -= 1
        else:
            i, j = i - 1, j - 1
            pairs.append((i, j))
    return pairs[::-1]


def _passages(document: ParsedDocument) -> tuple[Passage, ...]:
    return tuple(passage for block in document.blocks for passage in _split(block))


def _split(block: DocumentBlock) -> Iterator[Passage]:
    """Give a table row by row, so one new value does not mark the whole table."""
    if block.kind is not BlockKind.TABLE or not block.cells:
        yield Passage(block.page, block.box, block.text)
        return
    cells = sorted(block.cells, key=lambda cell: (cell.row, cell.column))
    for _, group in groupby(cells, key=lambda cell: cell.row):
        row = list(group)
        yield Passage(block.page, _around(row), " | ".join(cell.text for cell in row))


def _around(cells: list[TableCell]) -> NormalizedBox:
    boxes = [cell.box for cell in cells]
    return NormalizedBox(
        min(box.x0 for box in boxes),
        min(box.y0 for box in boxes),
        max(box.x1 for box in boxes),
        max(box.y1 for box in boxes),
    )
