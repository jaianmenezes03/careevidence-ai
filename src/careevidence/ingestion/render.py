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


def render_text(text: str, fields: Sequence[TextField]) -> tuple[bytes, PageTruth]:
    """Draw plain text and return the file with the boxes of its fields."""
    document = _Document(A5)
    page = document.new_page()
    boxes: dict[int, list[PlacedBox]] = {index: [] for index in range(len(fields))}
    baseline = page.height - MARGIN
    for start, end in wrap_ranges(text.rstrip("\n"), CHARACTERS_PER_LINE):
        baseline -= LINE_HEIGHT
        if baseline < MARGIN:
            page = document.new_page()
            baseline = page.height - MARGIN - LINE_HEIGHT
        page.text(MARGIN, baseline, text[start:end])
        for index, item in enumerate(fields):
            left, right = max(start, item.start), min(end, item.end)
            if left < right:
                offset = pdfmetrics.stringWidth(text[start:left], FONT, FONT_SIZE)
                boxes[index].append(page.box(MARGIN + offset, baseline, text[left:right]))
    truth = tuple(
        FieldTruth(item.name, text[item.start : item.end], tuple(boxes[index]))
        for index, item in enumerate(fields)
    )
    return document.finish(), PageTruth(truth, (), document.pages)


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
