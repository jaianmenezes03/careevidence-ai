"""Translate document records to table rows and back."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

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
from careevidence.domain.evidence import EvidenceRef, FhirLocator, PageLocator, PolicyLocator
from careevidence.domain.fhir import FhirReference
from careevidence.domain.validation import require

type Row = dict[str, Any]
type RowView = Mapping[Any, Any]

_VERSION_FIELDS = (
    "tenant_id",
    "patient_id",
    "document_id",
    "version_id",
    "content_sha256",
    "media_type",
    "size_bytes",
    "recorded_at",
    "effective_at",
    "supersedes",
)


def require_storable(rows: Iterable[Row]) -> None:
    """Refuse text that PostgreSQL cannot hold. A parser may produce it from a broken file."""
    for row in rows:
        for value in row.values():
            if isinstance(value, str):
                storable = "\x00" not in value and not any("\ud800" <= c <= "\udfff" for c in value)
                require(storable, "Text contains characters that cannot be stored.")


def version_to_row(version: DocumentVersion) -> Row:
    return {name: getattr(version, name) for name in _VERSION_FIELDS}


def version_from_row(row: RowView) -> DocumentVersion:
    return DocumentVersion(**{name: row[name] for name in _VERSION_FIELDS})


def pages_to_json(pages: tuple[PageFrame, ...]) -> str:
    return _dump([[page.number, page.width, page.height, page.rotation] for page in pages])


def block_to_row(block: DocumentBlock, position: int) -> Row:
    x0, y0, x1, y1 = block.box.as_tuple()
    cells = [
        [c.row, c.column, c.text, c.box.as_tuple(), c.confidence, c.is_header] for c in block.cells
    ]
    return {
        "block_id": block.block_id,
        "position": position,
        "kind": block.kind.value,
        "page": block.page,
        "x0": x0,
        "y0": y0,
        "x1": x1,
        "y1": y1,
        "text": block.text,
        "cells_json": _dump(cells),
        "confidence": block.confidence,
    }


def parsed_from_rows(
    parser_version: str, pages_json: str, blocks: Iterable[RowView]
) -> ParsedDocument:
    pages = tuple(PageFrame(*page) for page in json.loads(pages_json))
    return ParsedDocument(parser_version, pages, tuple(_block_from_row(row) for row in blocks))


def _block_from_row(row: RowView) -> DocumentBlock:
    return DocumentBlock(
        block_id=row["block_id"],
        kind=BlockKind(row["kind"]),
        page=row["page"],
        box=NormalizedBox(row["x0"], row["y0"], row["x1"], row["y1"]),
        text=row["text"],
        cells=tuple(
            TableCell(line, column, text, NormalizedBox(*box), confidence, is_header)
            for line, column, text, box, confidence, is_header in json.loads(row["cells_json"])
        ),
        confidence=row["confidence"],
    )


def parent_to_row(parent: ParentChunk, position: int) -> Row:
    return {
        "chunk_id": parent.parent_id,
        "parent_id": None,
        "position": position,
        "title": parent.title,
        "text": parent.text,
        "sources_json": None,
        "chunk_hash": None,
        "splitter_version": None,
        "token_count": None,
    }


def child_to_row(child: ChildChunk) -> Row:
    sources = [
        ["text", s.block_id, s.start, s.end]
        if isinstance(s, TextSpan)
        else ["rows", s.block_id, s.first_row, s.last_row]
        for s in child.sources
    ]
    return {
        "chunk_id": child.chunk_id,
        "parent_id": child.parent_id,
        "position": child.sibling_order,
        "title": None,
        "text": child.text,
        "sources_json": _dump(sources),
        "chunk_hash": child.chunk_hash,
        "splitter_version": child.splitter_version,
        "token_count": child.token_count,
    }


def parents_from_rows(rows: Iterable[RowView]) -> tuple[ParentChunk, ...]:
    """Rebuild parents from rows in ``position`` order."""
    parents: list[RowView] = []
    children: dict[str, list[ChildChunk]] = {}
    for row in rows:
        if row["parent_id"] is None:
            parents.append(row)
        else:
            children.setdefault(row["parent_id"], []).append(_child_from_row(row))
    return tuple(
        ParentChunk(
            row["chunk_id"], row["title"], row["text"], tuple(children.get(row["chunk_id"], ()))
        )
        for row in parents
    )


def _child_from_row(row: RowView) -> ChildChunk:
    return ChildChunk(
        chunk_id=row["chunk_id"],
        parent_id=row["parent_id"],
        sibling_order=row["position"],
        text=row["text"],
        sources=tuple(
            TextSpan(block_id, first, last) if kind == "text" else RowSpan(block_id, first, last)
            for kind, block_id, first, last in json.loads(row["sources_json"])
        ),
        chunk_hash=row["chunk_hash"],
        splitter_version=row["splitter_version"],
        token_count=row["token_count"],
    )


def evidence_to_row(evidence: EvidenceRef) -> Row:
    kind, *location = evidence.locator.identity()
    from_page = isinstance(evidence.locator, PageLocator)
    return {
        "evidence_id": evidence.evidence_id,
        "tenant_id": evidence.tenant_id,
        "patient_id": evidence.patient_id,
        "source_id": evidence.source_id,
        "source_version": evidence.source_version,
        "source_sha256": evidence.source_sha256,
        "locator_kind": kind,
        "locator_json": _dump(location),
        "document_id": evidence.source_id if from_page else None,
        "version_id": evidence.source_version if from_page else None,
    }


def evidence_from_row(row: RowView) -> EvidenceRef:
    return EvidenceRef(
        tenant_id=row["tenant_id"],
        patient_id=row["patient_id"],
        source_id=row["source_id"],
        source_version=row["source_version"],
        source_sha256=row["source_sha256"],
        locator=_locator(row["locator_kind"], json.loads(row["locator_json"])),
    )


def _locator(kind: str, location: list[Any]) -> PageLocator | FhirLocator | PolicyLocator:
    if kind == "page":
        page, box, quote, start, end, cell = location
        position = (cell[0], cell[1]) if cell else None
        return PageLocator(page, NormalizedBox(*box), quote, start, end, position)
    if kind == "fhir":
        reference, pointer = location
        return FhirLocator(FhirReference.parse(reference), pointer)
    policy_id, revision, section, effective_from = location
    return PolicyLocator(policy_id, revision, section, datetime.fromisoformat(effective_from))


def _dump(value: object) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=True)
