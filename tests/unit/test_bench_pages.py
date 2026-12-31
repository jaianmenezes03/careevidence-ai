"""The pages of the bench: every quote and table cell is where the labels say it is."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pypdfium2
import pytest

from careevidence.domain.bench import BenchCase, CellRange, SliceTag, SourceTable
from careevidence.domain.dataset import DatasetSplit
from careevidence.domain.documents import (
    BlockKind,
    DocumentBlock,
    NormalizedBox,
    PageFrame,
    ParsedDocument,
)
from careevidence.domain.entities import RequirementStatus
from careevidence.domain.errors import ValidationError
from careevidence.domain.fhir import FhirReference
from careevidence.ingestion.bench.catalog import CLUSTERS
from careevidence.ingestion.bench.corpus import BuiltCluster, build_cluster
from careevidence.ingestion.bench.derive import derive_cluster
from careevidence.ingestion.bench.labels import parse_tables, render_tables
from careevidence.ingestion.bench.pages import (
    PLAIN_PAGE,
    DocumentPage,
    parsed_page,
    render_page,
    source_tables,
)
from careevidence.ingestion.bench.plan import DocumentPlan, PageLayout
from careevidence.ingestion.bench.policies import load_bench_policies
from careevidence.ingestion.bench.records import document_text, reference_of
from careevidence.ingestion.bench.styles import TextKind, load_styles
from careevidence.ingestion.chunking import split_document
from careevidence.ingestion.corpus import state_at
from careevidence.ingestion.render_truth import TextField
from careevidence.ingestion.synthea import Resource
from tests.unit.test_bench_labels import FORM

pytestmark = pytest.mark.unit

DATA = Path(__file__).resolve().parents[2] / "data"
STYLES = load_styles(DATA / "bench" / "styles")
POLICIES = load_bench_policies(DATA)
BUILT = [build_cluster(plan, STYLES[plan.style_id]) for plan in CLUSTERS]
CASES = [bench for cluster in BUILT for bench in derive_cluster(cluster, POLICIES)]
RECORDS = {
    reference_of(r): r
    for cluster in BUILT
    for bundle in cluster.bundles
    for r in bundle.resources
    if r["resourceType"] == "DocumentReference"
}
PAGES = {reference: page for cluster in BUILT for reference, page in cluster.pages.items()}
SCANS = {PageLayout.POOR_SCAN, PageLayout.PARTIAL_SCAN, PageLayout.UNREADABLE}


def _with(layout: PageLayout) -> list[tuple[Resource, DocumentPage]]:
    return [(RECORDS[ref], page) for ref, page in PAGES.items() if page.layout is layout]


def _read(document: pypdfium2.PdfDocument, number: int, box: NormalizedBox) -> str:
    """Read a box with PDFium, which knows nothing about how the page was drawn."""
    page = document[number - 1]
    _, _, right, top = page.get_mediabox()
    x0, y0, x1, y1 = box.as_tuple()
    if page.get_rotation() == 90:
        area = (y0 * right, x0 * top, y1 * right, x1 * top)
    else:
        area = (x0 * right, (1 - y1) * top, x1 * right, (1 - y0) * top)
    return str(page.get_textpage().get_text_bounded(*area)).strip()


def test_every_quote_has_a_place_and_its_box_holds_it() -> None:
    read = 0
    for label in (label for bench in CASES for label in bench.evidence if label.is_text):
        resource = RECORDS[label.gold.reference]
        page = PAGES.get(label.gold.reference, PLAIN_PAGE)
        for quote in label.quotes:
            assert quote.places
            assert {p.cell is not None for p in quote.places} == {page.layout is PageLayout.TABLE}
        if page.layout in SCANS:
            continue
        content, _ = render_page(resource, page)
        document = pypdfium2.PdfDocument(content)
        for quote in label.quotes:
            parts = [_read(document, p.page, p.box) for p in quote.places]
            assert " ".join(parts) == " ".join([quote.text] * len(quote.ranges))
            read += 1
        assert (document[0].get_rotation() == 90) == (page.layout is PageLayout.ROTATED)
        document.close()
    assert read > 200


def test_a_cell_range_gives_the_text_of_its_cell_on_the_page() -> None:
    for resource, page in _with(PageLayout.TABLE):
        content, truth = render_page(resource, page)
        document = pypdfium2.PdfDocument(content)
        text = document_text(resource)
        for cell, drawn in zip(page.cells, truth.cells, strict=True):
            assert (cell.row, cell.column) == (drawn.row, drawn.column)
            assert text[cell.start : cell.end] == cell.text
            assert _read(document, drawn.place.page, drawn.place.box) == cell.text
        shown = "".join(document[0].get_textpage().get_text_bounded().split())
        assert sorted(shown) == sorted("".join(text.split()))
        document.close()


def test_a_scan_has_no_text_and_an_unreadable_line_is_dark() -> None:
    for layout in SCANS:
        resource, page = _with(layout)[0]
        text = document_text(resource)
        last = text.rstrip("\n").rindex("\n") + 1
        content, truth = render_page(resource, page, [TextField("x", last, len(text) - 1)])
        assert truth.fields[0].boxes
        document = pypdfium2.PdfDocument(content)
        assert document[0].get_textpage().get_text_bounded().strip() == ""
        document.close()


def _dark_share(content: bytes, area: tuple[float, float, float, float], below: int) -> float:
    image = pypdfium2.PdfDocument(content)[0].render(scale=2, grayscale=True).to_pil().convert("L")
    x0, y0, x1, y1 = area
    size = (x0 * image.width, y0 * image.height, x1 * image.width, y1 * image.height)
    values = image.crop(tuple(round(v) for v in size)).tobytes()
    return sum(v < below for v in values) / len(values)


def test_a_partial_page_lost_its_first_lines_and_keeps_every_quote() -> None:
    gold = {str(e.gold.reference): e for bench in CASES for e in bench.evidence}
    # A version signed after the review is drawn too, and it is no evidence.
    drawn = [
        (resource, page, gold[str(reference_of(resource))])
        for resource, page in _with(PageLayout.PARTIAL_SCAN)
        if str(reference_of(resource)) in gold
    ]
    assert len(drawn) == 17
    for resource, page, label in drawn:
        content, _ = render_page(resource, page)
        first = min(p.box.y0 for q in label.quotes for p in q.places)
        assert first > 0.09
        assert _dark_share(content, (0, 0, 1, first - 0.01), 120) > 0.99
        assert _dark_share(content, (0, first, 1, 1), 120) < 0.1


def test_a_partial_page_that_loses_a_quote_is_refused() -> None:
    resource, page = _with(PageLayout.PARTIAL_SCAN)[0]
    with pytest.raises(ValidationError, match="lost part"):
        render_page(resource, page, [TextField("title", 0, 4)])


def test_the_file_depends_only_on_the_record_and_its_layout() -> None:
    for layout in PageLayout:
        resource, page = (
            next((r, PLAIN_PAGE) for ref, r in RECORDS.items() if ref not in PAGES)
            if layout is PageLayout.PLAIN
            else _with(layout)[0]
        )
        text = document_text(resource)
        end = len(text.rstrip("\n"))
        fields = [TextField("last", end - 3, end)]
        assert render_page(resource, page)[0] == render_page(resource, page, fields)[0]


def _unreadable() -> Iterator[tuple[BenchCase, int]]:
    """No test asserts a label of ``confirmation``."""
    for bench in CASES:
        if bench.case.split is DatasetSplit.CONFIRMATION:
            continue
        for index, expected in enumerate(bench.case.expected):
            if expected.status is RequirementStatus.UNVERIFIED:
                yield bench, index


def test_an_unreadable_signature_is_unverified_and_never_told_by_the_record() -> None:
    found = list(_unreadable())
    assert len(found) == 7
    for bench, index in found:
        expected, label = bench.case.expected[index], bench.requirements[index]
        assert (expected.gold_evidence, label.alternatives) == ((), ())
        assert label.cause is SliceTag.UNREADABLE_FIELD
        (item,) = [d for d in bench.distractors if d.requirement_id == expected.requirement_id]
        assert item.kind is SliceTag.UNREADABLE_FIELD
        resource = RECORDS[item.reference]
        assert "authenticator" not in resource
        assert "[illegible]" in document_text(resource) or "[ilegível]" in document_text(resource)


def test_a_layout_slice_has_more_than_one_status() -> None:
    layouts = ("form_or_table", "rotated_page", "low_quality_scan", "partial_scan")
    for tag in layouts:
        held = [bench for bench in CASES if tag in bench.case.slice_tags]
        assert {bench.case.expected[0].status for bench in held} == {
            RequirementStatus.PRESENT,
            RequirementStatus.CONTRADICTORY,
        }


def _parsed_back(resource: Resource, page: DocumentPage) -> ParsedDocument:
    """Read the lines of a drawn page back, without the text of the record."""
    document = pypdfium2.PdfDocument(render_page(resource, page)[0])
    lines = [
        line.strip()
        for number in range(len(document))
        for line in document[number].get_textpage().get_text_bounded().splitlines()
        if line.strip()
    ]
    document.close()
    box = NormalizedBox(0, 0, 1, 1)
    blocks = [DocumentBlock(f"b{i}", BlockKind.PARAGRAPH, 1, box, x) for i, x in enumerate(lines)]
    return ParsedDocument("pdfium", (PageFrame(1, 600, 800),), tuple(blocks))


def test_the_chunk_count_is_the_one_of_the_drawn_pages() -> None:
    from careevidence.ingestion.bench.derive import _version

    cluster = BUILT[0]
    request = cluster.plan.cases[0]
    bench = derive_cluster(cluster, POLICIES)[0]
    records = state_at(cluster.bundle_of(request.patient), request.as_of)
    chunks = sum(
        len(parent.children)
        for r in records
        if r["resourceType"] == "DocumentReference"
        for parent in split_document(_version(r), _parsed_back(r, PLAIN_PAGE))
    )
    assert chunks == bench.chart.chunks > 60


def test_a_parsed_page_has_its_table_and_not_its_lost_lines() -> None:
    resource, page = _with(PageLayout.TABLE)[0]
    (table,) = [b for b in parsed_page(resource, page).blocks if b.kind is BlockKind.TABLE]
    assert [c.text for c in table.cells] == [c.text for c in page.cells]
    resource, page = _with(PageLayout.PARTIAL_SCAN)[0]
    shown = parsed_page(resource, page).blocks
    whole = parsed_page(resource, PLAIN_PAGE).blocks
    assert 0 < len(shown) < len(whole)
    assert [b.text for b in shown] == [b.text for b in whole][-len(shown) :]


def test_a_parsed_table_page_keeps_every_line_around_the_table() -> None:
    touching = 0
    for resource, page in _with(PageLayout.TABLE):
        text = document_text(resource)
        before, after = text[: page.cells[0].start], text[page.cells[-1].end :]
        around = [line for part in (before, after) for line in part.splitlines() if line.strip()]
        blocks = parsed_page(resource, page).blocks
        assert [b.text for b in blocks if b.kind is BlockKind.PARAGRAPH] == around
        touching += before.endswith("\n") and not before.endswith("\n\n")
    assert touching, "No title touches its table, so the test proves nothing."


def _tables(cluster: BuiltCluster) -> tuple[SourceTable, ...]:
    return source_tables((r for b in cluster.bundles for r in b.resources), cluster.pages)


def test_tables_are_written_and_read_back_whole() -> None:
    tables = tuple(table for cluster in BUILT for table in _tables(cluster))
    assert {t.reference for t in tables} == {
        ref for ref, page in PAGES.items() if page.layout is PageLayout.TABLE
    }
    content = render_tables(tables)
    assert parse_tables(content) == tables
    for table in tables:
        table.require_exact(document_text(RECORDS[table.reference]))
    with pytest.raises(ValidationError, match="does not match"):
        tables[0].require_exact("another text")


@pytest.mark.parametrize(
    "change",
    [
        {"extra": 1},
        {"file": ""},
        {"cells": []},
        {"cells": [{"row": 0, "column": 0, "text": "ab", "start": 0, "end": 3}]},
        {"cells": [{"row": True, "column": 0, "text": "ab", "start": 0, "end": 2}]},
        {"reference": "DocumentReference/cb.doc.1"},
    ],
)
def test_a_broken_table_file_is_refused(change: dict[str, Any]) -> None:
    table = SourceTable(FORM, "a.pdf", (CellRange(0, 0, "ab", 0, 2),))
    payload = json.loads(render_tables([table])) | change
    content = (json.dumps(payload, sort_keys=True) + "\n").encode()
    with pytest.raises(ValidationError):
        parse_tables(content)


@pytest.mark.parametrize(
    "cells",
    [
        (CellRange(0, 1, "ab", 0, 2), CellRange(0, 0, "c", 3, 4)),
        (CellRange(0, 0, "ab", 0, 2), CellRange(0, 1, "b", 1, 2)),
    ],
    ids=["order", "overlap"],
)
def test_cells_follow_the_text(cells: tuple[CellRange, ...]) -> None:
    with pytest.raises(ValidationError):
        SourceTable(FORM, "a.pdf", cells)
    with pytest.raises(ValidationError):
        CellRange(-1, 0, "a", 0, 1)
    with pytest.raises(ValidationError):
        CellRange(0, 0, " ", 0, 1)


def test_a_style_with_text_between_its_values_has_no_table() -> None:
    style = STYLES["cbs_19"]  # Every answer is on a line of its own, after a question.
    with pytest.raises(ValidationError):
        style.table_of(TextKind.REFERRAL_FORM, "any text")
    with pytest.raises(ValidationError, match="together"):
        style.table_of(
            TextKind.REFERRAL_FORM, "x\n" * style.texts[TextKind.REFERRAL_FORM].count("\n")
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"kind": TextKind.VISIT_NOTE, "layout": PageLayout.TABLE},
        {"signed": True, "layout": PageLayout.UNREADABLE},
    ],
)
def test_a_page_that_makes_no_sense_is_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        replace(DocumentPlan(TextKind.REFERRAL_FORM), **changes)
    with pytest.raises(ValidationError):
        DocumentPage(PageLayout.TABLE)


def test_a_table_names_the_version_of_its_source() -> None:
    unversioned = FhirReference.parse("DocumentReference/cb.doc.1")
    with pytest.raises(ValidationError):
        SourceTable(unversioned, "a.pdf", (CellRange(0, 0, "a", 0, 1),))
