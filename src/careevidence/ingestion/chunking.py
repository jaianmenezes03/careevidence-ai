"""Structure-aware parent-child chunking (ADR-004).

Sections become parents. Children are packed from units that are never cut: a sentence, a
form field or a table row. A unit larger than the limit becomes its own child, because an
oversized chunk is safer than a value separated from its unit.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from itertools import groupby, pairwise

from careevidence.domain.documents import (
    BlockKind,
    ChildChunk,
    DocumentBlock,
    DocumentVersion,
    ParentChunk,
    ParsedDocument,
    RowSpan,
    TextSpan,
)
from careevidence.domain.validation import require
from careevidence.ingestion.chunk_identity import chunk_hash, chunk_id, parent_id

_ALGORITHM = "structure_v1"
_TOKEN = re.compile(r"\w+|[^\w\s]")
# A sentence ends at . ! or ? only before a capital letter. A digit after a period may belong
# to a value or a reference number, so the text stays together.
_SENTENCE_END = re.compile(r"[.!?][\"')\]]*\s+(?=[\"'(\[]*[^\W\d_a-z])")
_BLANK_LINE = re.compile(r"\n[^\S\n]*\n\s*")
_ABBREVIATION = re.compile(
    r"(?:\b(?:dr|mr|mrs|ms|prof|st|no|ref|vs|approx|dept|fig|inc|e\.g|i\.e)|\b[A-Z])\.$",
    re.IGNORECASE,
)


def count_regex_tokens(text: str) -> int:
    """Count words and punctuation marks. No model is needed, so the result never drifts."""
    return sum(1 for _ in _TOKEN.finditer(text))


@dataclass(frozen=True, slots=True)
class SplitterConfig:
    """Splitter parameters. All of them are part of ``version``."""

    min_tokens: int = 250
    max_tokens: int = 500
    small_section_tokens: int = 60
    merged_section_tokens: int = 500
    tokenizer_name: str = "regex_v1"
    count_tokens: Callable[[str], int] = count_regex_tokens

    def __post_init__(self) -> None:
        require(0 < self.min_tokens <= self.max_tokens, "Invalid child size limits.")
        require(
            0 <= self.small_section_tokens <= self.merged_section_tokens,
            "Invalid section merge limits.",
        )
        require(bool(self.tokenizer_name), "Tokenizer name is mandatory.")

    @property
    def version(self) -> str:
        """Changing any parameter changes the version, so IDs cannot change silently."""
        sizes = (
            self.min_tokens,
            self.max_tokens,
            self.small_section_tokens,
            self.merged_section_tokens,
        )
        return "/".join((_ALGORITHM, self.tokenizer_name, "-".join(map(str, sizes))))


@dataclass(frozen=True, slots=True)
class _Unit:
    """Smallest piece that must stay whole: characters of a block, or one table row."""

    block: DocumentBlock
    start: int
    end: int


def split_document(
    version: DocumentVersion, parsed: ParsedDocument, config: SplitterConfig | None = None
) -> tuple[ParentChunk, ...]:
    """Split a parsed document. The same input and config always give the same chunks."""
    config = config or SplitterConfig()
    parents = []
    for index, section in enumerate(_merge_small(_sections(parsed.blocks), config)):
        units = [unit for block in section for unit in _units(block)]
        parent = parent_id(version, config.version, index)
        children = []
        for order, group in enumerate(_pack(units, config)):
            text, sources = _render(group), _sources(group)
            content_hash = chunk_hash(text, index, order, sources)
            children.append(
                ChildChunk(
                    chunk_id=chunk_id(version, config.version, content_hash),
                    parent_id=parent,
                    sibling_order=order,
                    text=text,
                    sources=sources,
                    chunk_hash=content_hash,
                    splitter_version=config.version,
                    token_count=config.count_tokens(text),
                )
            )
        title = next((b.text for b in section if b.kind is BlockKind.HEADING), "")
        parents.append(ParentChunk(parent, title, _render(units), tuple(children)))
    return tuple(parents)


def _sections(blocks: tuple[DocumentBlock, ...]) -> list[list[DocumentBlock]]:
    """Start a section at each heading; consecutive headings stay together."""
    sections: list[list[DocumentBlock]] = []
    for block in blocks:
        after_heading = bool(sections) and sections[-1][-1].kind is BlockKind.HEADING
        if not sections or (block.kind is BlockKind.HEADING and not after_heading):
            sections.append([])
        sections[-1].append(block)
    return sections


def _merge_small(
    sections: list[list[DocumentBlock]], config: SplitterConfig
) -> list[list[DocumentBlock]]:
    """Join a small section to its neighbor while the result stays under the cap."""

    def size(section: list[DocumentBlock]) -> int:
        return config.count_tokens(_render([u for block in section for u in _units(block)]))

    merged: list[list[DocumentBlock]] = []
    for section in sections:
        if merged:
            joined = [*merged[-1], *section]
            smallest = min(size(merged[-1]), size(section))
            if smallest < config.small_section_tokens and (
                size(joined) <= config.merged_section_tokens
            ):
                merged[-1] = joined
                continue
        merged.append(section)
    return merged


def _units(block: DocumentBlock) -> list[_Unit]:
    if block.kind is BlockKind.TABLE:
        _, body = _table_rows(block)
        return [_Unit(block, row, row + 1) for row in body]
    if block.kind is BlockKind.PARAGRAPH:
        return [_Unit(block, start, end) for start, end in _sentences(block.text)]
    return [_Unit(block, *_trim(block.text, 0, len(block.text)))]


def _sentences(text: str) -> Iterator[tuple[int, int]]:
    cuts = {match.end() for match in _BLANK_LINE.finditer(text)}
    for match in _SENTENCE_END.finditer(text):
        if _ABBREVIATION.search(text, 0, match.start() + 1) is None:
            cuts.add(match.end())
    edges = [0, *sorted(cuts), len(text)]
    for start, end in pairwise(edges):
        if text[start:end].strip():
            yield _trim(text, start, end)


def _trim(text: str, start: int, end: int) -> tuple[int, int]:
    piece = text[start:end]
    return start + len(piece) - len(piece.lstrip()), end - len(piece) + len(piece.rstrip())


def _pack(units: list[_Unit], config: SplitterConfig) -> list[list[_Unit]]:
    """Fill children up to the limit, then even out a last child that came out too small."""

    def size(group: list[_Unit]) -> int:
        return config.count_tokens(_render(group))

    groups: list[list[_Unit]] = []
    for unit in units:
        only_headings = bool(groups) and all(u.block.kind is BlockKind.HEADING for u in groups[-1])
        if groups and (only_headings or size([*groups[-1], unit]) <= config.max_tokens):
            groups[-1].append(unit)
        else:
            groups.append([unit])
    if len(groups) > 1:
        previous, last = groups[-2:]
        while (
            size(last) < config.min_tokens
            and len(previous) > 1
            and size(previous[:-1]) >= config.min_tokens
            and size([previous[-1], *last]) <= config.max_tokens
        ):
            last.insert(0, previous.pop())
    return groups


def _runs(units: list[_Unit]) -> Iterator[tuple[DocumentBlock, list[_Unit]]]:
    """Group consecutive units of the same block."""
    for _, group in groupby(units, key=lambda unit: unit.block.block_id):
        run = list(group)
        yield run[0].block, run


def _render(units: list[_Unit]) -> str:
    parts = []
    for block, run in _runs(units):
        if block.kind is BlockKind.TABLE:
            parts.append(_render_table(block, [unit.start for unit in run]))
        else:
            parts.append(block.text[run[0].start : run[-1].end])
    return "\n\n".join(parts)


def _sources(units: list[_Unit]) -> tuple[TextSpan | RowSpan, ...]:
    return tuple(
        RowSpan(block.block_id, run[0].start, run[-1].start)
        if block.kind is BlockKind.TABLE
        else TextSpan(block.block_id, run[0].start, run[-1].end)
        for block, run in _runs(units)
    )


def _table_rows(block: DocumentBlock) -> tuple[list[int], list[int]]:
    """Return leading header rows and body rows. A table of headers only is all body."""
    rows = sorted({cell.row for cell in block.cells})
    headers = {
        row for row in rows if all(cell.is_header for cell in block.cells if cell.row == row)
    }
    split = next((i for i, row in enumerate(rows) if row not in headers), 0)
    return rows[:split], rows[split:]


def _render_table(block: DocumentBlock, body: list[int]) -> str:
    """Write rows as Markdown, always under the table's own header."""
    header, _ = _table_rows(block)
    width = max(cell.column for cell in block.cells) + 1
    texts = {(cell.row, cell.column): _escape(cell.text) for cell in block.cells}

    def line(row: int) -> str:
        return "| " + " | ".join(texts.get((row, column), "") for column in range(width)) + " |"

    lines = [line(row) for row in header]
    if header:
        lines.append("|" + " --- |" * width)
    return "\n".join([*lines, *(line(row) for row in body)])


def _escape(text: str) -> str:
    return " ".join(text.replace("\\", "\\\\").replace("|", "\\|").split())
