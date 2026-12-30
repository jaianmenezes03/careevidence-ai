"""Exact page locators: build them from parsed blocks, and find them again.

A span counts characters inside the text of one block, or of one table cell when the locator has
a cell. The box is the one of that block or cell, so two tables of a page cannot be mixed up.
"""

from __future__ import annotations

from collections.abc import Iterator

from careevidence.domain.documents import (
    ChildChunk,
    DocumentBlock,
    DocumentVersion,
    NormalizedBox,
    ParsedDocument,
    TableCell,
    TextSpan,
)
from careevidence.domain.evidence import EvidenceRef, PageLocator
from careevidence.domain.validation import require


def locate_text(block: DocumentBlock, start: int, end: int) -> PageLocator:
    """Locate the characters ``[start, end)`` of a text block."""
    require(not block.cells, "Cite a table by its cells.")
    return PageLocator(block.page, block.box, block.text[start:end], start, end)


def locate_cell(block: DocumentBlock, cell: TableCell) -> PageLocator:
    """Locate the whole text of one cell of a table."""
    require(cell in block.cells, "The cell is not in this table.")
    position = (cell.row, cell.column)
    return PageLocator(block.page, cell.box, cell.text, 0, len(cell.text), position)


def cite_chunk(
    version: DocumentVersion, parsed: ParsedDocument, chunk: ChildChunk
) -> tuple[EvidenceRef, ...]:
    """Return one citation for each text span and each filled cell the chunk was made from."""
    return tuple(
        EvidenceRef(
            tenant_id=version.tenant_id,
            patient_id=version.patient_id,
            source_id=version.document_id,
            source_version=version.version_id,
            source_sha256=version.content_sha256,
            locator=locator,
        )
        for locator in _locators(parsed, chunk)
    )


def _locators(parsed: ParsedDocument, chunk: ChildChunk) -> Iterator[PageLocator]:
    blocks = {block.block_id: block for block in parsed.blocks}
    for source in chunk.sources:
        block = blocks.get(source.block_id)
        if block is None:
            require(False, "The chunk cites a block that is not in the document.")
        elif isinstance(source, TextSpan):
            yield locate_text(block, source.start, source.end)
        else:
            for cell in block.cells:
                if source.first_row <= cell.row <= source.last_row and cell.text.strip():
                    yield locate_cell(block, cell)


def resolves(parsed: ParsedDocument, locator: PageLocator) -> bool:
    """Tell whether the quote is exactly where the locator says."""
    return any(
        box == locator.box and text[locator.span_start : locator.span_end] == locator.quote
        for text, box in _texts_at(parsed, locator)
    )


def _texts_at(parsed: ParsedDocument, locator: PageLocator) -> Iterator[tuple[str, NormalizedBox]]:
    for block in parsed.blocks:
        if block.page != locator.page:
            continue
        if locator.cell is None and not block.cells:
            yield block.text, block.box
        for cell in block.cells:
            if (cell.row, cell.column) == locator.cell:
                yield cell.text, cell.box
