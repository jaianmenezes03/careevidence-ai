"""Draw the page of every document, and find the place of each quote and table cell on it.

Needs the ``docgen`` dependency group. The layout never enters a record, a file name or an index.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

from careevidence.domain.bench import (
    CellRange,
    EvidenceLabel,
    Quote,
    QuotePlace,
    SliceTag,
    SourceTable,
)
from careevidence.domain.documents import (
    BlockKind,
    DocumentBlock,
    NormalizedBox,
    PageFrame,
    ParsedDocument,
    TableCell,
)
from careevidence.domain.fhir import FhirReference, from_fhir_id
from careevidence.domain.validation import require
from careevidence.ingestion.bench.plan import PageLayout
from careevidence.ingestion.bench.records import document_text, illegible_range, reference_of
from careevidence.ingestion.render import (
    CHARACTERS_PER_LINE,
    render_form_table,
    render_text,
)
from careevidence.ingestion.render_truth import PageTruth, PlacedBox, TextField, wrap_ranges
from careevidence.ingestion.scan import CLEAN_SCAN, POOR_SCAN, scan_pdf
from careevidence.ingestion.synthea import Resource

LAYOUT_TAGS: Mapping[PageLayout, SliceTag] = {
    PageLayout.TABLE: SliceTag.FORM_OR_TABLE,
    PageLayout.ROTATED: SliceTag.ROTATED_PAGE,
    PageLayout.POOR_SCAN: SliceTag.LOW_QUALITY_SCAN,
    PageLayout.PARTIAL_SCAN: SliceTag.PARTIAL_SCAN,
}
_SERVICE = "service"
_GAP = 0.003  # Between the lost part of a page and the first line that is left.
_FRAME = PageFrame(1, 600, 800)
_WHOLE = NormalizedBox(0.0, 0.0, 1.0, 1.0)


@dataclass(frozen=True, slots=True)
class DocumentPage:
    """How one document version is drawn. ``cells`` is the table, when it has one."""

    layout: PageLayout = PageLayout.PLAIN
    cells: tuple[CellRange, ...] = ()

    def __post_init__(self) -> None:
        require(
            bool(self.cells) == (self.layout is PageLayout.TABLE),
            "A table, and only it, has cells.",
        )


# The documents that are not here have a plain page.
type Pages = Mapping[FhirReference, DocumentPage]
PLAIN_PAGE = DocumentPage()


def page_file(resource: Resource) -> str:
    """Name the only file of a document version. The name does not say how the page looks."""
    tenant = resource["meta"]["tag"][0]["code"]
    patient = from_fhir_id(resource["subject"]["reference"].split("/")[1])
    name = f"{from_fhir_id(resource['id'])}.v{resource['meta']['versionId']}.pdf"
    return f"documents/{tenant}/{patient}/{name}"


def render_page(
    resource: Resource, page: DocumentPage, fields: Sequence[TextField] = ()
) -> tuple[bytes, PageTruth]:
    """Draw one document version. The fields change the truth and never the file."""
    text = document_text(resource)
    if page.layout is PageLayout.TABLE:
        return render_form_table(text, page.cells, fields)
    if page.layout in (PageLayout.PLAIN, PageLayout.ROTATED):
        return render_text(text, fields, rotated=page.layout is PageLayout.ROTATED)
    seed = int.from_bytes(hashlib.sha256(page_file(resource).encode()).digest()[:4])
    if page.layout is PageLayout.POOR_SCAN:
        return scan_pdf(*render_text(text, fields), POOR_SCAN, seed)
    if page.layout is PageLayout.UNREADABLE:
        smudged = illegible_range(text)
        require(smudged is not None, "The text does not say what cannot be read.")
        return scan_pdf(*render_text(text, fields, smudged=smudged), CLEAN_SCAN, seed)
    service = TextField(_SERVICE, *_service_range(resource))
    content, truth = scan_pdf(
        *render_text(text, (*fields, service)), CLEAN_SCAN, seed, cut=_lost_part
    )
    lost = _lost_part(truth)
    kept = replace(truth, fields=truth.fields[:-1])
    require(
        all(p.page > 1 or p.box.y0 >= lost for item in kept.fields for p in item.boxes),
        "A deciding fact is in the lost part of the page.",
    )
    return content, kept


def _service_range(resource: Resource) -> tuple[int, int]:
    service = str(resource["description"]).split(": ", 1)[1]
    start = document_text(resource).index(service)
    return start, start + len(service)


def _lost_part(truth: PageTruth) -> float:
    """Everything above the line with the service, which is the first deciding fact of a form."""
    first = truth.fields[-1].boxes[0]
    require(first.page == 1, "The service is on the first page.")
    return first.box.y0 - _GAP


def place_quotes(label: EvidenceLabel, resource: Resource, page: DocumentPage) -> EvidenceLabel:
    """Add the place of every range of every quote, one box for each line."""
    ranges = [(quote, span) for quote in label.quotes for span in quote.ranges]
    fields = [TextField(quote.fact.value, *span) for quote, span in ranges]
    if not fields:
        return label
    _, truth = render_page(resource, page, fields)
    file = page_file(resource)
    found: dict[Quote, list[QuotePlace]] = {quote: [] for quote in label.quotes}
    for (quote, span), item in zip(ranges, truth.fields, strict=True):
        require(bool(item.boxes), "A quote is not on its page.")
        cell = _cell_of(span, page)
        found[quote] += [QuotePlace(file, p.page, _rounded(p), cell) for p in item.boxes]
    quotes = tuple(replace(quote, places=tuple(places)) for quote, places in found.items())
    return replace(label, quotes=quotes)


def _cell_of(span: tuple[int, int], page: DocumentPage) -> tuple[int, int] | None:
    if page.layout is not PageLayout.TABLE:
        return None
    held = [(c.row, c.column) for c in page.cells if c.start <= span[0] and span[1] <= c.end]
    require(len(held) == 1, "A quote of a table is inside one cell.")
    return held[0]


def _rounded(place: PlacedBox) -> NormalizedBox:
    return NormalizedBox(*(round(value, 5) for value in place.box.as_tuple()))


def source_tables(resources: Iterable[Resource], pages: Pages) -> tuple[SourceTable, ...]:
    """Return the table of every document that has one, gold or not."""
    return tuple(
        SourceTable(reference_of(resource), page_file(resource), page.cells)
        for resource in resources
        if (page := pages.get(reference_of(resource), PLAIN_PAGE)).cells
    )


def parsed_page(resource: Resource, page: DocumentPage) -> ParsedDocument:
    """Return what a perfect reader finds on the page: one paragraph per line, and the table.

    The splitter reads the kind and the text of a block, so every block has the same box.
    """
    text = document_text(resource)
    first, last = (page.cells[0].start, page.cells[-1].end) if page.cells else (0, 0)
    blocks: list[DocumentBlock] = []
    start = _first_kept(resource) if page.layout is PageLayout.PARTIAL_SCAN else 0
    for line in text[start:].splitlines(keepends=True):
        name = f"b{len(blocks)}"
        if page.cells and first <= start + len(line) and start < last:
            if not blocks or blocks[-1].kind is not BlockKind.TABLE:
                cells = tuple(TableCell(c.row, c.column, c.text, _WHOLE) for c in page.cells)
                body = text[first:last]
                blocks.append(DocumentBlock(name, BlockKind.TABLE, 1, _WHOLE, body, cells))
        elif line.strip():
            blocks.append(DocumentBlock(name, BlockKind.PARAGRAPH, 1, _WHOLE, line.rstrip("\n")))
        start += len(line)
    return ParsedDocument("bench_page_v1", (_FRAME,), tuple(blocks))


def _first_kept(resource: Resource) -> int:
    """Return the start of the drawn line with the service. The lines above it are lost."""
    service, _ = _service_range(resource)
    lines = wrap_ranges(document_text(resource).rstrip("\n"), CHARACTERS_PER_LINE)
    start = next(start for start, end in lines if start <= service < end)
    require(start > 0, "A partial page has lost at least one line.")
    return start
