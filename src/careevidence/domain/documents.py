"""Immutable documents, parsed structure, chunks and ingestion states (pure stdlib)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from math import isfinite

from careevidence.domain.validation import (
    require,
    require_aware,
    require_domain_id,
    require_sha256,
)

MIN_CELL_CONFIDENCE = 0.9
_EDGE_TOLERANCE = 1e-9


class DocumentState(StrEnum):
    """Processing state of one document version (ADR-004)."""

    INCOMPLETE = "INCOMPLETE"
    UNEMBEDDED = "UNEMBEDDED"
    FAILED = "FAILED"
    READY = "READY"


# READY has no entry on purpose: only H3, which computes embeddings, may add a path to it.
_TRANSITIONS: dict[DocumentState, frozenset[DocumentState]] = {
    DocumentState.INCOMPLETE: frozenset({DocumentState.UNEMBEDDED, DocumentState.FAILED}),
    DocumentState.UNEMBEDDED: frozenset({DocumentState.INCOMPLETE}),
    DocumentState.FAILED: frozenset({DocumentState.INCOMPLETE}),
}


def advance_state(current: DocumentState, target: DocumentState) -> DocumentState:
    """Return the target state, or fail when the transition is not listed."""
    require(
        target in _TRANSITIONS.get(current, frozenset()),
        f"Document state cannot change from {current} to {target}.",
    )
    return target


class BoxOrigin(StrEnum):
    """Corner a parser measures its coordinates from."""

    TOP_LEFT = "top_left"
    BOTTOM_LEFT = "bottom_left"


@dataclass(frozen=True, slots=True)
class PageFrame:
    """Page size before rotation, and the clockwise rotation applied when it is shown."""

    number: int
    width: float
    height: float
    rotation: int = 0

    def __post_init__(self) -> None:
        require(self.number >= 1, "Page numbers start at 1.")
        require(
            all(isfinite(side) and side > 0 for side in (self.width, self.height)),
            "Page size must be positive.",
        )
        require(self.rotation in (0, 90, 180, 270), "Unsupported page rotation.")


@dataclass(frozen=True, slots=True)
class NormalizedBox:
    """Box on the page as shown: 0..1 from the top-left corner."""

    x0: float
    y0: float
    x1: float
    y1: float

    def __post_init__(self) -> None:
        require(
            0 <= self.x0 < self.x1 <= 1 and 0 <= self.y0 < self.y1 <= 1,
            "Box must have an area inside the page.",
        )

    @classmethod
    def from_page(
        cls, box: tuple[float, float, float, float], frame: PageFrame, origin: BoxOrigin
    ) -> NormalizedBox:
        """Convert parser coordinates, the only place where origin and rotation are handled."""
        x0, y0, x1, y1 = (
            box[0] / frame.width,
            box[1] / frame.height,
            box[2] / frame.width,
            box[3] / frame.height,
        )
        if origin is BoxOrigin.BOTTOM_LEFT:
            y0, y1 = 1 - y1, 1 - y0
        if frame.rotation == 90:
            x0, y0, x1, y1 = 1 - y1, x0, 1 - y0, x1
        elif frame.rotation == 180:
            x0, y0, x1, y1 = 1 - x1, 1 - y1, 1 - x0, 1 - y0
        elif frame.rotation == 270:
            x0, y0, x1, y1 = y0, 1 - x1, y1, 1 - x0
        return cls(*(_snap_to_edge(value) for value in (x0, y0, x1, y1)))

    def as_tuple(self) -> tuple[float, float, float, float]:
        return (self.x0, self.y0, self.x1, self.y1)


def _snap_to_edge(value: float) -> float:
    """Absorb floating-point error at the page edge; a real overflow stays invalid."""
    if -_EDGE_TOLERANCE <= value < 0:
        return 0.0
    if 1 < value <= 1 + _EDGE_TOLERANCE:
        return 1.0
    return value


@dataclass(frozen=True, slots=True)
class DocumentVersion:
    """One immutable original. A correction is a new version, never an overwrite."""

    tenant_id: str
    patient_id: str
    document_id: str
    version_id: str
    content_sha256: str
    media_type: str
    size_bytes: int
    recorded_at: datetime
    effective_at: datetime | None = None
    supersedes: str | None = None

    def __post_init__(self) -> None:
        for value in (self.tenant_id, self.patient_id, self.document_id, self.version_id):
            require_domain_id(value)
        require_sha256(self.content_sha256)
        require(bool(self.media_type), "Media type is mandatory.")
        require(self.size_bytes > 0, "Document must not be empty.")
        require_aware(self.recorded_at, "recorded_at")
        if self.effective_at is not None:
            require_aware(self.effective_at, "effective_at")
        if self.supersedes is not None:
            require_domain_id(self.supersedes)
            require(self.supersedes != self.version_id, "A version cannot supersede itself.")

    @property
    def object_key(self) -> str:
        """Storage key built only from validated fields; it changes with the content."""
        return f"{self.tenant_id}/{self.document_id}/{self.version_id}/{self.content_sha256}"


@dataclass(frozen=True, slots=True)
class DocumentSummary:
    """One stored document. ``tombstoned_at`` is when its source was seen without it."""

    document_id: str
    last_recorded_at: datetime
    tombstoned_at: datetime | None


def version_as_of(
    versions: Iterable[DocumentVersion], as_of: datetime, *, tombstoned_at: datetime | None
) -> DocumentVersion | None:
    """Return the version in force at a point in time, or ``None`` before the first one.

    A version counts from the moment it was recorded, and a later correction never changes what
    was in force before it. From its tombstone on, a document has no version in force.
    """
    require_aware(as_of, "as_of")
    if tombstoned_at is not None and as_of >= tombstoned_at:
        return None
    known = [version for version in versions if version.recorded_at <= as_of]
    replaced = {version.supersedes for version in known}
    current = [version for version in known if version.version_id not in replaced]
    return max(current, key=lambda v: (v.recorded_at, v.version_id), default=None)


# Chunked and complete. A quarantined or unfinished document is not evidence of anything.
CITABLE_STATES = frozenset({DocumentState.UNEMBEDDED, DocumentState.READY})


class BlockKind(StrEnum):
    """Layout block types kept from the parser."""

    HEADING = "heading"
    PARAGRAPH = "paragraph"
    FORM_FIELD = "form_field"
    TABLE = "table"


def _require_confidence(value: float | None) -> None:
    require(value is None or 0 <= value <= 1, "Confidence must be between 0 and 1.")


@dataclass(frozen=True, slots=True)
class TableCell:
    """One table cell with its own location."""

    row: int
    column: int
    text: str = field(repr=False)
    box: NormalizedBox
    confidence: float | None = None
    is_header: bool = False

    def __post_init__(self) -> None:
        require(self.row >= 0 and self.column >= 0, "Cell position must not be negative.")
        _require_confidence(self.confidence)

    @property
    def needs_review(self) -> bool:
        """Unknown confidence is treated as low, so a parser gap never looks like certainty."""
        return self.confidence is None or self.confidence < MIN_CELL_CONFIDENCE


@dataclass(frozen=True, slots=True)
class DocumentBlock:
    """One layout block with its exact location."""

    block_id: str
    kind: BlockKind
    page: int
    box: NormalizedBox
    text: str = field(repr=False)
    cells: tuple[TableCell, ...] = ()
    confidence: float | None = None

    def __post_init__(self) -> None:
        require_domain_id(self.block_id)
        require(self.page >= 1, "Page numbers start at 1.")
        require(bool(self.text.strip()), "Block text is mandatory.")
        _require_confidence(self.confidence)
        require(
            bool(self.cells) == (self.kind is BlockKind.TABLE),
            "Tables, and only tables, must have cells.",
        )
        _require_unique(((cell.row, cell.column) for cell in self.cells), "Duplicate table cell.")


@dataclass(frozen=True, slots=True)
class ParsedDocument:
    """Parser output in our own terms. It stays untrusted until ingestion checks it."""

    parser_version: str
    pages: tuple[PageFrame, ...]
    blocks: tuple[DocumentBlock, ...]

    def __post_init__(self) -> None:
        require(bool(self.parser_version), "Parser version is mandatory.")
        require(bool(self.pages), "A parsed document needs at least one page.")
        numbers = [page.number for page in self.pages]
        _require_unique(numbers, "Duplicate page number.")
        _require_unique((block.block_id for block in self.blocks), "Duplicate block ID.")
        require(
            {block.page for block in self.blocks} <= set(numbers), "Block is on an unknown page."
        )


@dataclass(frozen=True, slots=True)
class TextSpan:
    """Characters ``[start, end)`` of one text block."""

    block_id: str
    start: int
    end: int

    def __post_init__(self) -> None:
        require_domain_id(self.block_id)
        require(0 <= self.start < self.end, "Text span must not be empty.")


@dataclass(frozen=True, slots=True)
class RowSpan:
    """Rows of one table, both ends included. Repeated headers are not part of it."""

    block_id: str
    first_row: int
    last_row: int

    def __post_init__(self) -> None:
        require_domain_id(self.block_id)
        require(0 <= self.first_row <= self.last_row, "Row span must not be empty.")


@dataclass(frozen=True, slots=True)
class ChildChunk:
    """Retrieval unit cut from a parent.

    Text blocks are copied verbatim and tables are written as Markdown. ``sources`` gives the
    exact origin of every part; citations use it, never the chunk text.
    """

    chunk_id: str
    parent_id: str
    sibling_order: int
    text: str = field(repr=False)
    sources: tuple[TextSpan | RowSpan, ...]
    chunk_hash: str
    splitter_version: str
    token_count: int

    def __post_init__(self) -> None:
        require_domain_id(self.chunk_id)
        require_domain_id(self.parent_id)
        require(self.sibling_order >= 0, "Sibling order must not be negative.")
        require(bool(self.text.strip()), "Chunk text is mandatory.")
        require(bool(self.sources), "A chunk must point to its sources.")
        require_sha256(self.chunk_hash)
        require(bool(self.splitter_version), "Splitter version is mandatory.")
        require(self.token_count > 0, "Token count must be positive.")


@dataclass(frozen=True, slots=True)
class ParentChunk:
    """Structural section that groups its children in reading order."""

    parent_id: str
    title: str = field(repr=False)
    text: str = field(repr=False)
    children: tuple[ChildChunk, ...]

    def __post_init__(self) -> None:
        require_domain_id(self.parent_id)
        require(bool(self.children), "A parent needs at least one child.")
        require(
            all(child.parent_id == self.parent_id for child in self.children),
            "Child belongs to another parent.",
        )
        require(
            [child.sibling_order for child in self.children] == list(range(len(self.children))),
            "Children must be in order, without gaps.",
        )


def _require_unique(values: Iterable[object], message: str) -> None:
    items = list(values)
    require(len(items) == len(set(items)), message)
