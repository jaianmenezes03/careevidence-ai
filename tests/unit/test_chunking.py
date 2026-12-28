"""Parent-child chunking: nothing cut, nothing lost, stable identities."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from itertools import pairwise

import pytest
from hypothesis import given
from hypothesis import strategies as st

from careevidence.domain.documents import (
    BlockKind,
    ChildChunk,
    DocumentBlock,
    DocumentVersion,
    NormalizedBox,
    PageFrame,
    ParentChunk,
    ParsedDocument,
    RowSpan,
    TableCell,
    TextSpan,
)
from careevidence.domain.errors import ValidationError
from careevidence.ingestion.chunking import SplitterConfig, count_regex_tokens, split_document

BOX = NormalizedBox(0, 0, 1, 1)
VERSION = DocumentVersion(
    tenant_id="tenant_alpha",
    patient_id="patient_syn_01",
    document_id="doc_syn_001_01",
    version_id="v1",
    content_sha256="a" * 64,
    media_type="application/pdf",
    size_bytes=10,
    recorded_at=datetime(2026, 5, 1, tzinfo=UTC),
)
SMALL = SplitterConfig(
    min_tokens=10, max_tokens=20, small_section_tokens=0, merged_section_tokens=0
)
HEADER = ("Test", "Value", "Unit")


def _text(block_id: str, text: str, kind: BlockKind = BlockKind.PARAGRAPH) -> DocumentBlock:
    return DocumentBlock(block_id, kind, 1, BOX, text)


def _table(block_id: str, rows: list[tuple[str, ...]], headers: int = 1) -> DocumentBlock:
    cells = tuple(
        TableCell(r, c, value, BOX, 0.99, is_header=r < headers)
        for r, row in enumerate(rows)
        for c, value in enumerate(row)
    )
    return DocumentBlock(block_id, BlockKind.TABLE, 1, BOX, "table", cells)


def _parsed(*blocks: DocumentBlock) -> ParsedDocument:
    return ParsedDocument("parser_v1", (PageFrame(1, 100, 100),), blocks)


def _children(parents: tuple[ParentChunk, ...]) -> list[ChildChunk]:
    return [child for parent in parents for child in parent.children]


def _split(*blocks: DocumentBlock, config: SplitterConfig = SMALL) -> list[ChildChunk]:
    return _children(split_document(VERSION, _parsed(*blocks), config))


LAB_ROWS = [HEADER, *((f"Test{i}", f"{i}.5", "g/dL") for i in range(12))]

# Two letters at least: "A." is an initial, which the splitter keeps with the next words.
words = st.text(alphabet="abcxyz", min_size=2, max_size=6)
sentence = st.lists(words, min_size=1, max_size=12).map(lambda w: " ".join(w).capitalize() + ".")
paragraph = st.lists(sentence, min_size=1, max_size=8).map(" ".join)
rows = st.lists(st.tuples(words, words, words), min_size=1, max_size=15)
content = st.one_of(
    paragraph.map(lambda text: (BlockKind.PARAGRAPH, text)),
    paragraph.map(lambda text: (BlockKind.FORM_FIELD, text)),
    words.map(lambda text: (BlockKind.HEADING, text)),
    rows.map(lambda body: (BlockKind.TABLE, body)),
)


@st.composite
def documents(draw: st.DrawFn) -> ParsedDocument:
    blocks = []
    for index, (kind, value) in enumerate(draw(st.lists(content, min_size=1, max_size=8))):
        block_id = f"block_{index}"
        if isinstance(value, str):
            blocks.append(_text(block_id, value, kind))
        else:
            blocks.append(_table(block_id, [HEADER, *value]))
    return _parsed(*blocks)


@pytest.mark.unit
@given(parsed=documents(), small=st.integers(0, 20))
def test_property_every_source_part_appears_once_in_order_and_uncut(
    parsed: ParsedDocument, small: int
) -> None:
    config = replace(SMALL, small_section_tokens=small, merged_section_tokens=30)
    blocks = {block.block_id: block for block in parsed.blocks}
    covered: dict[str, list[tuple[int, int]]] = {block_id: [] for block_id in blocks}
    for child in _children(split_document(VERSION, parsed, config)):
        position = 0
        for source in child.sources:
            block = blocks[source.block_id]
            if isinstance(source, TextSpan):
                quote = block.text[source.start : source.end]
                assert quote[-1] == "." or source.end == len(block.text)
                covered[source.block_id].append((source.start, source.end))
            else:
                last = [c.text for c in block.cells if c.row == source.last_row]
                quote = f"| {' | '.join(last)} |"
                covered[source.block_id].append((source.first_row, source.last_row + 1))
            position = child.text.index(quote, position)
        assert child.token_count == count_regex_tokens(child.text)

    for block in parsed.blocks:
        spans = covered[block.block_id]
        if block.kind is BlockKind.TABLE:
            assert spans[0][0] == 1
            assert spans[-1][1] == max(cell.row for cell in block.cells) + 1
            assert all(a[1] == b[0] for a, b in pairwise(spans))
        else:
            assert " ".join(block.text[a:b] for a, b in spans) == block.text


@pytest.mark.unit
@given(parsed=documents())
def test_property_only_a_single_unit_or_heading_may_pass_the_limit(parsed: ParsedDocument) -> None:
    kinds = {block.block_id: block.kind for block in parsed.blocks}
    for child in _split(*parsed.blocks):
        if child.token_count > SMALL.max_tokens:
            body = [s for s in child.sources if kinds[s.block_id] is not BlockKind.HEADING]
            assert len(body) <= 1
            for source in body:
                if isinstance(source, RowSpan):
                    assert source.first_row == source.last_row
                else:
                    assert ". " not in child.text or kinds[source.block_id] is BlockKind.FORM_FIELD


@pytest.mark.unit
def test_every_table_chunk_repeats_the_header_and_keeps_rows_whole() -> None:
    config = replace(SMALL, max_tokens=60)
    children = _split(_table("table_1", LAB_ROWS), config=config)
    assert len(children) > 1
    for child in children:
        lines = child.text.split("\n")
        assert lines[:2] == ["| Test | Value | Unit |", "| --- | --- | --- |"]
        assert len(lines) > 2
    body = [line for child in children for line in child.text.split("\n")[2:]]
    assert body == [f"| {' | '.join(row)} |" for row in LAB_ROWS[1:]]
    spans = [source for child in children for source in child.sources]
    # 20 header tokens plus 11 per row: three rows fit in 60.
    assert spans == [RowSpan("table_1", first, first + 2) for first in (1, 4, 7, 10)]


@pytest.mark.unit
def test_form_field_stays_whole_even_with_several_sentences() -> None:
    text = "Reason: First part. Second part."
    config = SplitterConfig(1, 1, 0, 0)
    field = _text("block_1", text, BlockKind.FORM_FIELD)
    assert [child.text for child in _split(field, config=config)] == [text]


@pytest.mark.unit
def test_tables_without_body_or_header_and_with_gaps_keep_their_content() -> None:
    assert [c.text for c in _split(_table("table_1", [HEADER]))] == ["| Test | Value | Unit |"]
    assert _split(_table("table_1", [("a", "b")], headers=0))[0].text == "| a | b |"
    table = _table("table_1", [("a|b", "c\nd"), ("e", "f")], headers=0)
    gap = replace(table, cells=table.cells[:3])
    assert _split(gap)[0].text == "| a\\|b | c d |\n| e |  |"


@pytest.mark.unit
@pytest.mark.parametrize(
    "text",
    [
        "Hemoglobin was 7.2 g/dL on 2026-05-01 per Dr. Alder in room No. 12.",
        "Signed by J. Smith. 14 days later nothing changed.",
        "Hemoglobin\n7.2\ng/dL",
        "Compare e.g. Test A vs. Test B.",
    ],
)
def test_values_units_and_names_stay_in_one_unit(text: str) -> None:
    config = SplitterConfig(1, 1, 0, 0)
    assert [child.text for child in _split(_text("block_1", text), config=config)] == [text]


@pytest.mark.unit
def test_sentences_and_paragraphs_split_when_the_limit_requires_it() -> None:
    text = 'First one. Second one! "Third" one?\n\nfourth without capital'
    config = SplitterConfig(1, 1, 0, 0)
    assert [child.text for child in _split(_text("block_1", text), config=config)] == [
        "First one.",
        "Second one!",
        '"Third" one?',
        "fourth without capital",
    ]


@pytest.mark.unit
def test_headings_start_parents_and_never_stand_alone() -> None:
    long_sentence = " ".join(["Word"] * 30) + "."
    parents = split_document(
        VERSION,
        _parsed(
            _text("block_0", "Intro."),
            _text("block_1", "Referral", BlockKind.HEADING),
            _text("block_2", "Details", BlockKind.HEADING),
            _text("block_3", long_sentence),
            _text("block_4", "Results", BlockKind.HEADING),
            _table("block_5", LAB_ROWS[:3]),
        ),
        SMALL,
    )
    assert [parent.title for parent in parents] == ["", "Referral", "Results"]
    assert parents[1].children[0].text == f"Referral\n\nDetails\n\n{long_sentence}"
    assert parents[2].children[0].text.startswith("Results\n\n| Test |")


@pytest.mark.unit
def test_small_sections_merge_only_up_to_the_cap() -> None:
    blocks = [
        block
        for i in range(4)
        for block in (
            _text(f"head_{i}", f"Title{i}", BlockKind.HEADING),
            _text(f"body_{i}", "Four words are here."),
        )
    ]
    merging = replace(SMALL, small_section_tokens=10, merged_section_tokens=12)
    for config, expected in [(SMALL, 4), (merging, 2)]:
        parents = split_document(VERSION, _parsed(*blocks), config)
        assert len(parents) == expected
    assert all(count_regex_tokens(parent.text) <= 12 for parent in parents)


@pytest.mark.unit
def test_default_children_stay_between_250_and_500_tokens() -> None:
    text = " ".join(["Nine short words are in this one plain sentence."] * 58)
    children = _split(_text("block_1", text), config=SplitterConfig())
    assert count_regex_tokens(text) == 580
    assert [child.token_count for child in children] == [330, 250]


@pytest.mark.unit
def test_ids_repeat_and_change_only_with_source_or_splitter() -> None:
    parsed = _parsed(_text("block_1", "One here. Two here."), _table("block_2", LAB_ROWS))

    def ids(version: DocumentVersion, config: SplitterConfig = SMALL) -> set[str]:
        parents = split_document(version, parsed, config)
        children = [child.chunk_id for child in _children(parents)]
        assert len(children) == len(set(children))
        return {*children, *(parent.parent_id for parent in parents)}

    base = ids(VERSION)
    assert ids(replace(VERSION)) == base
    assert ids(replace(VERSION, recorded_at=datetime(2026, 6, 1, tzinfo=UTC))) == base
    for changed in [
        replace(VERSION, tenant_id="tenant_beta"),
        replace(VERSION, patient_id="patient_syn_02"),
        replace(VERSION, document_id="doc_syn_001_02"),
        replace(VERSION, version_id="v2"),
        replace(VERSION, content_sha256="b" * 64),
    ]:
        assert ids(changed).isdisjoint(base)
    for config in [
        replace(SMALL, min_tokens=9),
        replace(SMALL, max_tokens=21),
        replace(SMALL, merged_section_tokens=1),
        replace(SMALL, small_section_tokens=1, merged_section_tokens=1),
        replace(SMALL, tokenizer_name="other_v1"),
    ]:
        assert config.version != SMALL.version
        assert ids(VERSION, config).isdisjoint(base)


@pytest.mark.unit
def test_repeated_text_gets_distinct_ids_and_an_empty_document_gets_no_chunk() -> None:
    config = SplitterConfig(1, 1, 0, 0)
    children = _split(_text("block_1", "Same here. Same here."), config=config)
    assert children[0].text == children[1].text
    assert children[0].chunk_id != children[1].chunk_id
    assert split_document(VERSION, _parsed()) == ()


@pytest.mark.unit
@pytest.mark.parametrize("sizes", [(0, 1, 0, 0), (2, 1, 0, 0), (1, 1, -1, 0), (1, 1, 2, 1)])
def test_invalid_config_is_rejected(sizes: tuple[int, int, int, int]) -> None:
    with pytest.raises(ValidationError):
        SplitterConfig(*sizes)
