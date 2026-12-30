"""Draw synthetic documents as PDF files, recording where every value was drawn.

Needs the ``docgen`` dependency group. Output is byte for byte reproducible: the font is
embedded, dates are fixed and page content is not compressed.
"""

from __future__ import annotations

import io
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import reportlab
from reportlab.lib.pagesizes import A4, A5
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from careevidence.domain.bench import CellRange
from careevidence.domain.documents import NormalizedBox
from careevidence.ingestion.render_truth import (
    CellTruth,
    FieldTruth,
    PageTruth,
    PlacedBox,
    TextField,
    wrap_ranges,
)

FONT = "Vera"
FONT_SIZE = 8.5
LINE_HEIGHT = 15.0
MARGIN = 36.0
CHARACTERS_PER_LINE = 62
ROWS_PER_PAGE = 6
COLUMN_WIDTHS = (303.0, 70.0, 70.0, 80.0)
CELL_PADDING = 4.0
_FORM_COLUMNS = (170.0, 353.0)
_SMUDGE_WIDTH = 190.0
_TITLE = "Synthetic document"


@dataclass(frozen=True, slots=True)
class TableStyle:
    """Ruling varies by writing style, so tables with and without lines both exist."""

    horizontal_lines: bool
    vertical_lines: bool
    title: str


@dataclass(slots=True)
class _Page:
    """Drawing surface in points, measured from the bottom-left of the page as shown."""

    canvas: Canvas
    number: int
    width: float
    height: float

    def text(self, x: float, baseline: float, value: str) -> None:
        self.canvas.setFont(FONT, FONT_SIZE)
        self.canvas.drawString(x, baseline, value)

    def box(self, x: float, baseline: float, value: str) -> PlacedBox:
        """Box around drawn text, from the font descent to its ascent."""
        right = x + pdfmetrics.stringWidth(value, FONT, FONT_SIZE)
        top = baseline + 0.93 * FONT_SIZE
        bottom = baseline - 0.24 * FONT_SIZE
        return PlacedBox(
            self.number,
            NormalizedBox(
                x / self.width,
                1 - top / self.height,
                right / self.width,
                1 - bottom / self.height,
            ),
        )


@dataclass(slots=True)
class _Document:
    size: tuple[float, float]
    rotated: bool = False
    pages: int = 0
    _buffer: io.BytesIO = field(default_factory=io.BytesIO)
    _canvas: Canvas | None = None

    def new_page(self) -> _Page:
        width, height = self.size
        if self._canvas is None:
            if FONT not in pdfmetrics.getRegisteredFontNames():
                path = Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"
                pdfmetrics.registerFont(TTFont(FONT, str(path)))
            self._canvas = Canvas(self._buffer, pagesize=self.size, invariant=1, pageCompression=0)
            self._canvas.setTitle(_TITLE)
        else:
            self._canvas.showPage()
        self.pages += 1
        if self.rotated:
            # The page is stored sideways, so a reader must turn it 90 degrees clockwise.
            # ReportLab swaps the stored page size by itself.
            self._canvas.setPageRotation(90)
            self._canvas.transform(0, 1, -1, 0, height, 0)
        return _Page(self._canvas, self.pages, width, height)

    def finish(self) -> bytes:
        assert self._canvas is not None
        self._canvas.showPage()
        self._canvas.save()
        return self._buffer.getvalue()


@dataclass(slots=True)
class _FieldBoxes:
    """Collects the boxes of the fields while the text is drawn piece by piece."""

    text: str
    fields: Sequence[TextField]
    boxes: dict[int, list[PlacedBox]] = field(default_factory=dict)

    def add(self, page: _Page, x: float, baseline: float, start: int, end: int) -> None:
        """Note the fields inside ``[start, end)``, which was drawn at this place."""
        for index, item in enumerate(self.fields):
            left, right = max(start, item.start), min(end, item.end)
            if left < right:
                offset = pdfmetrics.stringWidth(self.text[start:left], FONT, FONT_SIZE)
                place = page.box(x + offset, baseline, self.text[left:right])
                self.boxes.setdefault(index, []).append(place)

    def truth(self) -> tuple[FieldTruth, ...]:
        return tuple(
            FieldTruth(
                item.name, self.text[item.start : item.end], tuple(self.boxes.get(index, ()))
            )
            for index, item in enumerate(self.fields)
        )


def render_text(
    text: str,
    fields: Sequence[TextField],
    *,
    rotated: bool = False,
    smudged: tuple[int, int] | None = None,
) -> tuple[bytes, PageTruth]:
    """Draw plain text and return the file with the boxes of its fields.

    A dark mark replaces the ``smudged`` characters, which are not in the file at all.
    """
    document = _Document(A5, rotated)
    page = document.new_page()
    found = _FieldBoxes(text, fields)
    baseline = page.height - MARGIN
    for start, end in wrap_ranges(text.rstrip("\n"), CHARACTERS_PER_LINE):
        baseline -= LINE_HEIGHT
        if baseline < MARGIN:
            page = document.new_page()
            baseline = page.height - MARGIN - LINE_HEIGHT
        if smudged is not None and start <= smudged[0] < end:
            before = text[start : smudged[0]]
            page.text(MARGIN, baseline, before)
            left = MARGIN + pdfmetrics.stringWidth(before, FONT, FONT_SIZE)
            page.canvas.rect(left, baseline - 3, _SMUDGE_WIDTH, LINE_HEIGHT - 3, stroke=0, fill=1)
            end = smudged[0]
        else:
            page.text(MARGIN, baseline, text[start:end])
        found.add(page, MARGIN, baseline, start, end)
    return document.finish(), PageTruth(found.truth(), (), document.pages)


def render_form_table(
    text: str, table: Sequence[CellRange], fields: Sequence[TextField]
) -> tuple[bytes, PageTruth]:
    """Draw a short form on one page, with the lines of ``table`` as a ruled table."""
    document = _Document(A4)
    page = document.new_page()
    found = _FieldBoxes(text, fields)
    first, last = table[0].start, table[-1].end
    edges = [MARGIN]
    for width in _FORM_COLUMNS:
        edges.append(edges[-1] + width)
    baseline = page.height - MARGIN
    cells: list[CellTruth] = []

    def draw_lines(start: int, end: int) -> None:
        nonlocal baseline
        for left, right in wrap_ranges(text[start:end], CHARACTERS_PER_LINE):
            baseline -= LINE_HEIGHT
            page.text(MARGIN, baseline, text[start + left : start + right])
            found.add(page, MARGIN, baseline, start + left, start + right)

    before = text.rfind("\n", 0, first) + 1
    if before:
        draw_lines(0, before - 1)
    top = baseline - 0.5 * LINE_HEIGHT
    rows = table[-1].row + 1
    for cell in table:
        if pdfmetrics.stringWidth(cell.text, FONT, FONT_SIZE) > (
            _FORM_COLUMNS[cell.column] - 2 * CELL_PADDING
        ):
            raise ValueError(f"Table text does not fit its column: {cell.text}")
        x = edges[cell.column] + CELL_PADDING
        line = top - (cell.row + 0.7) * LINE_HEIGHT
        page.text(x, line, cell.text)
        found.add(page, x, line, cell.start, cell.end)
        place = page.box(x, line, cell.text)
        cells.append(CellTruth(cell.row, cell.column, cell.text, False, place))
    bottom = top - rows * LINE_HEIGHT
    page.canvas.setLineWidth(0.5)
    for row in range(rows + 1):
        page.canvas.line(MARGIN, top - row * LINE_HEIGHT, edges[-1], top - row * LINE_HEIGHT)
    for edge in edges:
        page.canvas.line(edge, top, edge, bottom)
    baseline = bottom
    rest = text[last:].rstrip("\n")
    if rest.strip():
        draw_lines(text.index("\n", last) + 1, last + len(rest))
    return document.finish(), PageTruth(found.truth(), tuple(cells), document.pages)


def _rule_table(page: _Page, style: TableStyle, top: float, rows: int) -> None:
    bottom = top - rows * LINE_HEIGHT
    right = MARGIN + sum(COLUMN_WIDTHS)
    page.canvas.setLineWidth(0.5)
    if style.horizontal_lines:
        for row in range(rows + 1):
            page.canvas.line(MARGIN, top - row * LINE_HEIGHT, right, top - row * LINE_HEIGHT)
    if style.vertical_lines:
        x = MARGIN
        for width in (0.0, *COLUMN_WIDTHS):
            x += width
            page.canvas.line(x, top, x, bottom)


def render_table(
    style: TableStyle,
    caption: Sequence[tuple[str, str, str]],
    header: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    rotated: bool = False,
) -> tuple[bytes, PageTruth]:
    """Draw a table that repeats its header on every page. Caption is (name, label, value)."""
    document = _Document(A4, rotated)
    fields: list[FieldTruth] = []
    cells: list[CellTruth] = []

    def draw_row(page: _Page, baseline: float, row: int, values: Sequence[str]) -> None:
        x = MARGIN
        for column, (value, width) in enumerate(zip(values, COLUMN_WIDTHS, strict=True)):
            if pdfmetrics.stringWidth(value, FONT, FONT_SIZE) > width - 2 * CELL_PADDING:
                raise ValueError(f"Table text does not fit its column: {value}")
            page.text(x + CELL_PADDING, baseline, value)
            place = page.box(x + CELL_PADDING, baseline, value)
            cells.append(CellTruth(row, column, value, row == 0, place))
            x += width

    for first in range(0, len(rows), ROWS_PER_PAGE):
        page = document.new_page()
        baseline = page.height - MARGIN - LINE_HEIGHT
        page.text(MARGIN, baseline, style.title)
        for name, label, value in caption:
            baseline -= LINE_HEIGHT
            page.text(MARGIN, baseline, f"{label} {value}")
            if first == 0:
                offset = pdfmetrics.stringWidth(f"{label} ", FONT, FONT_SIZE)
                place = page.box(MARGIN + offset, baseline, value)
                fields.append(FieldTruth(name, value, (place,)))
        shown = rows[first : first + ROWS_PER_PAGE]
        top = baseline - LINE_HEIGHT
        _rule_table(page, style, top, len(shown) + 1)
        for index, values in enumerate([header, *shown]):
            text_line = top - index * LINE_HEIGHT - 0.7 * LINE_HEIGHT
            draw_row(page, text_line, 0 if index == 0 else first + index, values)
    return document.finish(), PageTruth(tuple(fields), tuple(cells), document.pages)


def move_boxes(truth: PageTruth, move: Callable[[NormalizedBox], NormalizedBox]) -> PageTruth:
    """Apply the same geometric change to every box."""

    def moved(place: PlacedBox) -> PlacedBox:
        return PlacedBox(place.page, move(place.box))

    return PageTruth(
        tuple(FieldTruth(f.name, f.text, tuple(map(moved, f.boxes))) for f in truth.fields),
        tuple(CellTruth(c.row, c.column, c.text, c.is_header, moved(c.place)) for c in truth.cells),
        truth.page_count,
    )
