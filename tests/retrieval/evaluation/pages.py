"""Say where every block of a read page is in the source text, for the passage scorers."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from careevidence.domain.bench import SourceTable
from careevidence.domain.documents import BlockKind, DocumentBlock, ParsedDocument
from careevidence.domain.fhir import FhirReference
from careevidence.domain.validation import require
from tests.retrieval.evaluation.executions import BlockPlace, BlockPlaces


def page_places(
    texts: Mapping[FhirReference, str],
    pages: Mapping[FhirReference, ParsedDocument],
    tables: Iterable[SourceTable],
) -> BlockPlaces:
    """Place the blocks of every page. The cells of a table come from the bench."""
    tables = tuple(tables)
    by_source = {table.reference: table for table in tables}
    require(len(by_source) == len(tables), "A source version has two tables.")
    return {
        reference: _places(texts[reference], page, by_source.get(reference))
        for reference, page in pages.items()
    }


def _places(text: str, page: ParsedDocument, table: SourceTable | None) -> dict[str, BlockPlace]:
    """Walk from the end, because a partial scan loses its first lines and never its last."""
    starts: list[int] = []
    end = len(text)
    for block in reversed(page.blocks):
        start = text.rfind(block.text, 0, end)
        require(start >= 0, "A block is not in the source text.")
        require(not text[start + len(block.text) : end].strip(), "The page has a gap.")
        starts.append(start)
        end = start
    shown = [block for block in page.blocks if block.kind is BlockKind.TABLE]
    places: dict[str, BlockPlace] = {
        block.block_id: start for block, start in zip(page.blocks, reversed(starts), strict=True)
    }
    require(len(shown) == (table is not None), "The page and the bench disagree on the table.")
    if table is not None:
        _check_cells(shown[0], text, table)
        places[shown[0].block_id] = table.cells
    return places


def _check_cells(block: DocumentBlock, text: str, table: SourceTable) -> None:
    """Rows are matched by number, so the page must number them as the bench does."""
    table.require_exact(text)
    # A chunk repeats the header of its table, and its row span leaves the header out.
    require(not any(cell.is_header for cell in block.cells), "A header row has no place yet.")
    require(
        {(cell.row, cell.column, cell.text) for cell in block.cells}
        == {(cell.row, cell.column, cell.text) for cell in table.cells},
        "The page has other cells than the bench.",
    )
