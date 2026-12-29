"""Behavior every document parser must have. Provide a ``parser`` fixture.

The document is ``tests/fixtures/parser/digital.pdf``, whose content is known.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from careevidence.domain.documents import BlockKind, ParsedDocument
from careevidence.domain.errors import QuarantineError, QuarantineReason
from careevidence.domain.ports import DocumentParserPort

RECORDINGS = Path("tests/fixtures/parser")
CONTENT = (RECORDINGS / "digital.pdf").read_bytes()
TABLE = [
    ["Test", "Result", "Unit", "Date"],
    ["Hemoglobin", "7.2", "g/dL", "2026-05-01"],
    ["Creatinine", "1.14", "mg/dL", "2026-05-01"],
    ["Glucose", "103.5", "mg/dL", "2026-05-02"],
    ["Potassium", "4.1", "mmol/L", "2026-05-02"],
]


def rows_of(parsed: ParsedDocument) -> list[list[str]]:
    (table,) = [block for block in parsed.blocks if block.kind is BlockKind.TABLE]
    rows: dict[int, list[str]] = {}
    for cell in table.cells:
        rows.setdefault(cell.row, []).append(cell.text)
    return list(rows.values())


class ParserContract:
    @pytest.fixture
    def parsed(self, parser: DocumentParserPort) -> ParsedDocument:
        return parser.parse(CONTENT, "application/pdf")

    def test_every_value_and_unit_of_the_table_is_exact(self, parsed: ParsedDocument) -> None:
        assert rows_of(parsed) == TABLE

    def test_only_the_first_row_is_a_header(self, parsed: ParsedDocument) -> None:
        cells = [cell for block in parsed.blocks for cell in block.cells]
        assert {cell.row for cell in cells if cell.is_header} == {0}
        assert all(cell.is_header for cell in cells if cell.row == 0)

    def test_blocks_come_in_reading_order(self, parsed: ParsedDocument) -> None:
        assert parsed.blocks[0].kind is BlockKind.HEADING
        assert parsed.blocks[0].text == "LABORATORY REPORT"
        tops = [block.box.y0 for block in parsed.blocks]
        assert tops == sorted(tops)

    def test_table_and_cells_agree_on_where_they_are(self, parsed: ParsedDocument) -> None:
        # Docling measures the table from the bottom of the page and its cells from the top.
        (table,) = [block for block in parsed.blocks if block.cells]
        x0, y0, x1, y1 = table.box.as_tuple()
        for cell in table.cells:
            assert x0 <= cell.box.x0 < cell.box.x1 <= x1
            assert y0 <= cell.box.y0 < cell.box.y1 <= y1

    def test_the_parser_names_its_version(self, parsed: ParsedDocument) -> None:
        assert parsed.parser_version.startswith("docling-")

    def test_the_same_document_gives_the_same_result(self, parser: DocumentParserPort) -> None:
        first, second = (parser.parse(CONTENT, "application/pdf") for _ in range(2))
        assert first == second

    def test_another_media_type_is_refused(self, parser: DocumentParserPort) -> None:
        with pytest.raises(QuarantineError) as caught:
            parser.parse(CONTENT, "text/plain")
        assert caught.value.reason is QuarantineReason.UNSUPPORTED_TYPE
