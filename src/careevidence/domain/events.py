"""Document change events for the transactional outbox (ADR-021, pure stdlib)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from careevidence.domain.documents import DocumentState
from careevidence.domain.validation import (
    require,
    require_aware,
    require_domain_id,
    require_sha256,
)

SCHEMA_VERSION = 1


class DocumentEventType(StrEnum):
    """What changed in a document."""

    VERSION_ADDED = "document.version_added"
    PARSED = "document.parsed"
    CHUNKED = "document.chunked"
    STATE_CHANGED = "document.state_changed"
    TOMBSTONED = "document.tombstoned"


@dataclass(frozen=True, slots=True)
class DocumentEvent:
    """One committed change, described only by IDs, versions and hashes.

    ``projection_version`` grows by one with each change of the document, so a consumer can
    ignore everything that is not newer than what it already applied. The outbox has no
    row-level security until H5, so the payload never carries document text.
    """

    event_type: DocumentEventType
    tenant_id: str
    patient_id: str
    document_id: str
    version_id: str
    content_sha256: str
    state: DocumentState
    projection_version: int
    occurred_at: datetime

    def __post_init__(self) -> None:
        for value in (self.tenant_id, self.patient_id, self.document_id, self.version_id):
            require_domain_id(value)
        require_sha256(self.content_sha256)
        require(self.projection_version >= 1, "Projection versions start at 1.")
        require_aware(self.occurred_at, "occurred_at")

    @property
    def event_id(self) -> str:
        """Stable ID: a document has exactly one event per projection version."""
        material = [self.tenant_id, self.document_id, self.projection_version]
        canonical = json.dumps(material, separators=(",", ":"))
        return f"evt_{hashlib.sha256(canonical.encode()).hexdigest()[:40]}"

    def payload(self) -> dict[str, str]:
        return {
            "patient_id": self.patient_id,
            "document_id": self.document_id,
            "version_id": self.version_id,
            "content_sha256": self.content_sha256,
            "state": self.state.value,
        }
