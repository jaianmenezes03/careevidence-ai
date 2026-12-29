"""Table rows and page blocks keep their place in the source text, on the pages of the bench."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import replace

import pytest

from careevidence.domain.bench import CellRange, SourceTable
from careevidence.domain.documents import (
    BlockKind,
    DocumentBlock,
    NormalizedBox,
    PageFrame,
    ParsedDocument,
    RowSpan,
    TableCell,
)
from careevidence.domain.errors import ValidationError
from careevidence.evaluation.scorers.retrieval import QuoteTarget
from careevidence.ingestion.bench.catalog import CLUSTERS
from careevidence.ingestion.bench.corpus import assemble, build_cluster
from careevidence.ingestion.bench.derive import derive_cluster
from careevidence.ingestion.bench.labels import parse_tables, render_tables
from careevidence.ingestion.bench.pages import PLAIN_PAGE, parsed_page, source_tables
from careevidence.ingestion.bench.plan import ClusterPlan
from careevidence.ingestion.bench.policies import load_bench_policies
from careevidence.ingestion.bench.records import reference_of
from careevidence.ingestion.bench.styles import load_styles
from careevidence.retrieval.scope import PatientSource
from tests.contract.fhir_contract import FIXTURE_DIR, scope_for
from tests.retrieval.builders import fixture_chunks, fixture_texts
from tests.retrieval.evaluation.bench import bench_questions
from tests.retrieval.evaluation.executions import source_ranges
from tests.retrieval.evaluation.pages import page_places
from tests.retrieval.evaluation.reachability import unreachable_quotes
from tests.unit.test_bench_labels import FORM

DATA = FIXTURE_DIR.parents[1]
STYLES = load_styles(DATA / "bench" / "styles")
TEXT = "Letter\n\nService: Imaging\nDate: 2026-01-02\nSigned"
CELLS = (
    CellRange(0, 0, "Service:", 8, 16),
    CellRange(0, 1, "Imaging", 17, 24),
    CellRange(1, 0, "Date:", 25, 30),
    CellRange(1, 1, "2026-01-02", 31, 41),
)
TABLE = SourceTable(FORM, "form.pdf", CELLS)
BOX = NormalizedBox(0, 0, 1, 1)


def table_block(cells: Iterable[TableCell] | None = None) -> DocumentBlock:
    drawn = [TableCell(c.row, c.column, c.text, BOX) for c in CELLS]
    return DocumentBlock(
        "b1", BlockKind.TABLE, 1, BOX, TEXT[8:41], tuple(drawn if cells is None else cells)
    )


def paragraph(name: str, text: str) -> DocumentBlock:
    return DocumentBlock(name, BlockKind.PARAGRAPH, 1, BOX, text)


def places(
    *blocks: DocumentBlock, text: str = TEXT, tables: tuple[SourceTable, ...] = (TABLE,)
) -> object:
    page = ParsedDocument("test", (PageFrame(1, 1, 1),), blocks)
    return page_places({FORM: text}, {FORM: page}, tables)[FORM]


FIRST, LAST = paragraph("b0", "Letter"), paragraph("b2", "Signed")


def test_text_has_its_start_and_a_table_has_the_range_of_every_cell() -> None:
    assert places(FIRST, table_block(), LAST) == {"b0": 0, "b1": CELLS, "b2": 42}


def test_a_page_that_lost_its_first_lines_is_placed_from_the_end() -> None:
    text = "same\nother\nsame\nlast"
    kept = paragraph("b0", "same"), paragraph("b1", "last")
    assert places(*kept, text=text, tables=()) == {"b0": 11, "b1": 16}


def test_a_page_that_differs_from_the_bench_is_refused() -> None:
    drawn = table_block().cells
    header = [replace(cell, is_header=cell.row == 0) for cell in drawn]
    moved = [replace(cell, row=cell.row + 1) for cell in drawn]
    shifted = replace(TABLE, cells=(*CELLS[:-1], CellRange(1, 1, "2026-01-02", 32, 42)))
    for blocks, tables, message in (
        ((FIRST, LAST), (TABLE,), "gap"),
        ((FIRST, table_block()), (TABLE,), "gap"),
        ((paragraph("b0", "Other"), table_block(), LAST), (TABLE,), "not in the source"),
        ((FIRST, table_block(), LAST), (), "disagree on the table"),
        ((paragraph("b0", TEXT),), (TABLE,), "disagree on the table"),
        ((FIRST, table_block(header), LAST), (TABLE,), "header row"),
        ((FIRST, table_block(moved), LAST), (TABLE,), "other cells"),
        ((FIRST, table_block(drawn[:-1]), LAST), (TABLE,), "other cells"),
        ((FIRST, table_block(), LAST), (shifted,), "does not match its source"),
        ((FIRST, table_block(), LAST), (TABLE, TABLE), "two tables"),
    ):
        with pytest.raises(ValidationError, match=message):
            places(*blocks, tables=tables)


def check_clusters(plans: Iterable[ClusterPlan]) -> Counter[str]:
    """Check the place of every chunk, and that no quote of a label is out of reach."""
    clusters = [build_cluster(plan, STYLES[plan.style_id]) for plan in plans]
    policies = load_bench_policies(DATA)
    cases = [bench for cluster in clusters for bench in derive_cluster(cluster, policies)]
    layouts = {ref: page for cluster in clusters for ref, page in cluster.pages.items()}
    corpus = assemble(clusters)
    records = {
        reference_of(resource): resource
        for bundle in corpus.bundles
        for resource in bundle.resources
        if resource["resourceType"] == "DocumentReference"
    }
    pages = {ref: parsed_page(r, layouts.get(ref, PLAIN_PAGE)) for ref, r in records.items()}
    tables = parse_tables(render_tables(source_tables(records.values(), layouts)))
    texts = fixture_texts(corpus)
    placed = page_places(texts, pages, tables)
    chunks = fixture_chunks(corpus, lambda resource: pages[reference_of(resource)])
    seen = Counter(page.layout.value for page in layouts.values())
    for item in chunks:
        assert isinstance(item.source, PatientSource)
        text = texts[item.source.pointer.reference]
        ranges = source_ranges(item, placed)
        assert ranges
        shown = item.chunk.text.replace(r"\|", "|")  # A table in a chunk escapes its bars.
        assert all(text[start:end] in shown for start, end in ranges)
        seen["row_chunks"] += any(isinstance(span, RowSpan) for span in item.chunk.sources)
    in_tables = {str(table.reference) for table in tables}
    for question in bench_questions(cases):
        patient = scope_for(question.case.patient_id, question.case.tenant_id)
        assert unreachable_quotes(question, chunks, placed, patient=patient) == ()
        seen["questions"] += 1
        seen["table_quotes"] += sum(
            isinstance(target, QuoteTarget) and target.source.source in in_tables
            for need in question.label.needs
            for alternative in need.alternatives
            for target in alternative
        )
    return seen


def test_a_search_can_find_every_quote_on_the_pages_of_a_cluster() -> None:
    """Cluster 6 has two tables and a page without its first lines."""
    seen = check_clusters(plan for plan in CLUSTERS if plan.number == 6)
    assert (seen["table"], seen["partial_scan"], seen["row_chunks"]) == (2, 1, 2)
    assert seen["table_quotes"] > 0
