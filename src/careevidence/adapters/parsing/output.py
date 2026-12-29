"""The JSON a parser container writes, and its conversion to our own blocks.

The container reports what the parser found and decides nothing. Every rule about headers,
units and doubt is applied here, where it can be tested without the parser.
"""

from __future__ import annotations

from math import isnan
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict
from pydantic import ValidationError as SchemaError

from careevidence.adapters.parsing.tables import RawCell, build_cells
from careevidence.domain.documents import (
    BlockKind,
    BoxOrigin,
    DocumentBlock,
    NormalizedBox,
    PageFrame,
    ParsedDocument,
)
from careevidence.domain.errors import QuarantineError, QuarantineReason, ValidationError

_TABLE = "table"
# Labels of the pinned Docling version. An unknown one fails, so an upgrade cannot lose text.
_TEXT_KINDS = {
    "title": BlockKind.HEADING,
    "section_header": BlockKind.HEADING,
    "text": BlockKind.PARAGRAPH,
    "paragraph": BlockKind.PARAGRAPH,
    "list_item": BlockKind.PARAGRAPH,
    "caption": BlockKind.PARAGRAPH,
    "footnote": BlockKind.PARAGRAPH,
    "page_header": BlockKind.PARAGRAPH,
    "page_footer": BlockKind.PARAGRAPH,
    "checkbox_selected": BlockKind.FORM_FIELD,
    "checkbox_unselected": BlockKind.FORM_FIELD,
}

type Coordinates = tuple[float, float, float, float]
type Origin = Literal["TOPLEFT", "BOTTOMLEFT"]


def _missing_when_nan(value: object) -> object:
    """Docling writes NaN for a score it did not compute."""
    return None if isinstance(value, float) and isnan(value) else value


type Confidence = Annotated[float | None, BeforeValidator(_missing_when_nan)]


class _Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class _Page(_Record):
    number: int
    width: float
    height: float
    rotation: int = 0


class _Cell(_Record):
    row: int
    column: int
    text: str
    header: bool
    box: Coordinates | None
    origin: Origin | None
    confidence: Confidence = None


class _Item(_Record):
    label: str
    text: str
    page: int
    box: Coordinates
    origin: Origin
    confidence: Confidence = None
    cells: tuple[_Cell, ...] = ()


class _Output(_Record):
    contract: Literal[1]
    parser_version: str
    pages: tuple[_Page, ...]
    items: tuple[_Item, ...]


def parse_output(output: bytes) -> ParsedDocument:
    """Convert parser output, or raise ``QuarantineError`` when it breaks the contract."""
    try:
        return _to_document(_Output.model_validate_json(output))
    except (SchemaError, ValidationError):
        # Both messages can quote the document.
        raise QuarantineError(QuarantineReason.PARSER_OUTPUT_INVALID) from None


def _to_document(output: _Output) -> ParsedDocument:
    frames = {p.number: PageFrame(p.number, p.width, p.height, p.rotation) for p in output.pages}
    if len(frames) != len(output.pages):
        raise ValidationError("Duplicate page number.")
    blocks = []
    for index, item in enumerate(output.items, start=1):
        frame = frames.get(item.page)
        if frame is None:
            raise ValidationError("Item is on an unknown page.")
        block = _block(f"block_{index}", item, frame)
        if block is not None:
            blocks.append(block)
    return ParsedDocument(output.parser_version, tuple(frames.values()), tuple(blocks))


def _block(block_id: str, item: _Item, frame: PageFrame) -> DocumentBlock | None:
    box = _box(item.box, item.origin, frame)
    if item.label == _TABLE:
        cells = build_cells([raw for cell in item.cells if (raw := _raw_cell(cell, frame))])
        text = "\n".join(cell.text for cell in cells)
        return DocumentBlock(
            block_id, BlockKind.TABLE, frame.number, box, text, cells, item.confidence
        )
    kind = _TEXT_KINDS.get(item.label)
    if kind is None or item.cells:
        raise ValidationError("Unknown item label.")
    if not item.text.strip():
        return None
    return DocumentBlock(block_id, kind, frame.number, box, item.text, confidence=item.confidence)


def _raw_cell(cell: _Cell, frame: PageFrame) -> RawCell | None:
    if cell.box is None or cell.origin is None:
        # Text that cannot be located cannot be cited. An empty cell loses nothing.
        if cell.text.strip():
            raise ValidationError("Cell text has no location.")
        return None
    box = _box(cell.box, cell.origin, frame)
    return RawCell(cell.row, cell.column, cell.text, box, cell.confidence, cell.header)


def _box(box: Coordinates, origin: Origin, frame: PageFrame) -> NormalizedBox:
    # Docling mixes both origins in one document, so each box is converted by its own.
    corner = BoxOrigin.TOP_LEFT if origin == "TOPLEFT" else BoxOrigin.BOTTOM_LEFT
    return NormalizedBox.from_page(box, frame, corner)
