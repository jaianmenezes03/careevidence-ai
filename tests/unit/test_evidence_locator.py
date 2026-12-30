"""Generated citations point at their exact text, and any change breaks them."""

from __future__ import annotations

import io
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image

from careevidence.adapters.parsing.recorded import RecordedParser
from careevidence.domain.audit import AuditAction, AuditEvent, AuditOutcome
from careevidence.domain.documents import (
    BlockKind,
    ChildChunk,
    DocumentBlock,
    NormalizedBox,
    PageFrame,
    ParsedDocument,
    RowSpan,
    TableCell,
    TextSpan,
)
from careevidence.domain.errors import QuarantineError, UpstreamDataError, ValidationError
from careevidence.domain.evidence import EvidenceRef, PageLocator
from careevidence.evidence.locator import cite_chunk, locate_cell, locate_text, resolves
from careevidence.evidence.page_image import draw_citation
from careevidence.evidence.verification import require_verified
from careevidence.ingestion.chunking import SplitterConfig, split_document
from tests.contract.document_repository_contract import NOW, make_version, new_scope

H2 = Path("data/fixtures/h2/documents/tenant_alpha/patient_syn_02")
FILES = (
    H2 / "labdoc_syn_02.v1.r1.pdf",
    H2 / "labdoc_syn_02.v1.r2.pdf",
    Path("tests/fixtures/parser/digital.pdf"),
)
PARSER = RecordedParser.from_directory(Path("tests/fixtures/parser"))
VERSION = make_version(new_scope())


def _box(top: float) -> NormalizedBox:
    return NormalizedBox(0.1, top, 0.4, top + 0.05)


def _table(name: str, top: float, texts: list[str]) -> DocumentBlock:
    cells = tuple(
        TableCell(row, 0, text, _box(top + row * 0.06), is_header=row == 0)
        for row, text in enumerate(texts)
    )
    return DocumentBlock(name, BlockKind.TABLE, 1, _box(top), "table", cells)


# Two tables with a cell at the same position and the same text, so only the box differs.
TWICE = ParsedDocument(
    "fake/1",
    (PageFrame(1, 600, 800), PageFrame(2, 600, 800)),
    (
        DocumentBlock("b_text", BlockKind.PARAGRAPH, 1, _box(0.02), "Value 9.1 and again 9.1."),
        _table("b_one", 0.2, ["Result", "9.1", " "]),
        _table("b_two", 0.6, ["Result", "9.1", "7.0"]),
        DocumentBlock("b_next", BlockKind.PARAGRAPH, 2, _box(0.02), "Value 8.0 on this page."),
    ),
)


def _chunk(*sources: TextSpan | RowSpan) -> ChildChunk:
    return ChildChunk("chunk_1", "parent_1", 0, "text", sources, "0" * 64, "s/1", 1)


def _locators(citations: tuple[EvidenceRef, ...]) -> list[PageLocator]:
    return [c.locator for c in citations if isinstance(c.locator, PageLocator)]


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.name)
@pytest.mark.parametrize("limits", [(250, 500), (1, 1)], ids=["default", "small"])
def test_every_generated_citation_of_a_real_parse_resolves(
    path: Path, limits: tuple[int, int]
) -> None:
    parsed = PARSER.parse(path.read_bytes(), "application/pdf")
    config = SplitterConfig(
        min_tokens=limits[0], max_tokens=limits[1], small_section_tokens=0, merged_section_tokens=0
    )
    parents = split_document(VERSION, parsed, config)
    children = [child for parent in parents for child in parent.children]
    citations = [c for child in children for c in cite_chunk(VERSION, parsed, child)]
    for citation in citations:
        assert require_verified(citation, VERSION, parsed) == citation.locator
    cells = {
        (cell.row, cell.column)
        for block in parsed.blocks
        for cell in block.cells
        if not cell.is_header
    }
    cited = [locator.cell for locator in _locators(tuple(citations)) if locator.cell is not None]
    assert sorted(cited) == sorted(cells)


def test_citations_of_a_chunk_are_its_spans_and_its_filled_cells() -> None:
    chunk = _chunk(TextSpan("b_text", 6, 9), RowSpan("b_one", 1, 2), RowSpan("b_two", 2, 2))
    found = [
        (x.quote, x.span_start, x.cell, x.box) for x in _locators(cite_chunk(VERSION, TWICE, chunk))
    ]
    assert found == [
        ("9.1", 6, None, _box(0.02)),
        ("9.1", 0, (1, 0), TWICE.blocks[1].cells[1].box),
        ("7.0", 0, (2, 0), TWICE.blocks[2].cells[2].box),
    ]


def test_a_chunk_of_another_document_is_refused() -> None:
    with pytest.raises(ValidationError):
        cite_chunk(VERSION, TWICE, _chunk(TextSpan("b_other", 0, 3)))


def test_tables_are_cited_by_cell_and_only_by_their_own() -> None:
    text, one, two, _ = TWICE.blocks
    with pytest.raises(ValidationError):
        locate_text(one, 0, 3)
    with pytest.raises(ValidationError):
        locate_cell(two, one.cells[1])
    with pytest.raises(ValidationError):
        locate_text(text, 20, 99)


CELL = locate_cell(TWICE.blocks[1], TWICE.blocks[1].cells[1])
TEXT = locate_text(TWICE.blocks[0], 6, 9)
ALTERED = [
    replace(TEXT, page=2),
    replace(TEXT, page=3),
    replace(TEXT, box=_box(0.021)),
    replace(TEXT, quote="9.7"),
    replace(TEXT, span_start=7, span_end=10),
    replace(TEXT, span_start=60, span_end=63),
    replace(TEXT, cell=(1, 0)),
    replace(CELL, cell=None),
    replace(CELL, cell=(2, 0)),
    replace(CELL, cell=(9, 9)),
    replace(CELL, box=_box(0.5)),
    replace(CELL, quote="9.10", span_end=4),
]


@pytest.mark.parametrize("locator", ALTERED)
def test_an_altered_locator_does_not_resolve(locator: PageLocator) -> None:
    assert resolves(TWICE, CELL)
    assert resolves(TWICE, TEXT)
    assert not resolves(TWICE, locator)


@pytest.mark.parametrize(
    "change",
    [
        {"tenant_id": "tenant_beta"},
        {"patient_id": "patient_other"},
        {"document_id": "doc_other"},
        {"version_id": "v2"},
        {"content_sha256": "f" * 64},
    ],
    ids=lambda change: next(iter(change)),
)
def test_a_citation_of_another_source_is_refused(change: dict[str, str]) -> None:
    (citation,) = cite_chunk(VERSION, TWICE, _chunk(TextSpan("b_text", 6, 9)))
    assert require_verified(citation, VERSION, TWICE) == TEXT
    with pytest.raises(UpstreamDataError):
        require_verified(citation, replace(VERSION, **change), TWICE)


def test_the_drawn_box_surrounds_the_cited_cell() -> None:
    """The outline is where the box says, and the ink of the word is inside it."""
    content = FILES[0].read_bytes()
    parsed = PARSER.parse(content, "application/pdf")
    table = next(block for block in parsed.blocks if block.cells)
    cell = next(cell for cell in table.cells if cell.text == "74.51")
    image = Image.open(io.BytesIO(draw_citation(content, locate_cell(table, cell))))
    red = [
        (index % image.width, index // image.width)
        for index, pixel in enumerate(image.get_flattened_data())
        if pixel == (220, 0, 0)
    ]
    x0, y0, x1, y1 = cell.box.as_tuple()
    edges = (
        min(x for x, _ in red),
        min(y for _, y in red),
        max(x for x, _ in red),
        max(y for _, y in red),
    )
    wanted = (x0 * image.width, y0 * image.height, x1 * image.width, y1 * image.height)
    assert all(abs(edge - want) <= 5 for edge, want in zip(edges, wanted, strict=True))
    inside = image.convert("L").crop(tuple(round(value) for value in wanted))
    assert inside.getextrema()[0] < 100


def test_an_unreadable_file_draws_nothing() -> None:
    with pytest.raises(QuarantineError):
        draw_citation(b"%PDF- broken", CELL)


def test_an_audit_field_must_fit() -> None:
    event = AuditEvent(
        "aud_1", "t", "a", AuditAction.READ_EVIDENCE, "ev_1", AuditOutcome.ALLOWED, "-", NOW
    )
    for change in ({"actor_id": "a" * 65}, {"actor_id": ""}, {"resource_ref": "r" * 129}):
        with pytest.raises(ValidationError):
            replace(event, **change)
