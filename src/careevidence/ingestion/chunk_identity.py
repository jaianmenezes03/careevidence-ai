"""Content-addressed identities for chunks (ADR-004)."""

from __future__ import annotations

import hashlib
import json
import unicodedata

from careevidence.domain.documents import DocumentVersion, RowSpan, TextSpan


def _digest(material: object) -> str:
    canonical = json.dumps(material, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _position(source: TextSpan | RowSpan) -> list[object]:
    if isinstance(source, TextSpan):
        return ["text", source.block_id, source.start, source.end]
    return ["rows", source.block_id, source.first_row, source.last_row]


def chunk_hash(
    text: str, parent_index: int, sibling_order: int, sources: tuple[TextSpan | RowSpan, ...]
) -> str:
    """Hash normalized content plus structural position. It names no tenant or document."""
    normalized = " ".join(unicodedata.normalize("NFC", text).split())
    return _digest([normalized, parent_index, sibling_order, [_position(s) for s in sources]])


def _source_identity(version: DocumentVersion, splitter_version: str) -> list[str]:
    return [
        version.tenant_id,
        version.patient_id,
        version.document_id,
        version.version_id,
        version.content_sha256,
        splitter_version,
    ]


def parent_id(version: DocumentVersion, splitter_version: str, parent_index: int) -> str:
    return f"parent_{_digest([*_source_identity(version, splitter_version), parent_index])[:40]}"


def chunk_id(version: DocumentVersion, splitter_version: str, content_hash: str) -> str:
    return f"chunk_{_digest([*_source_identity(version, splitter_version), content_hash])[:40]}"
