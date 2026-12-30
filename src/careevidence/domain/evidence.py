"""Evidence references with exact locators and derived identifiers (pure stdlib)."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime

from careevidence.domain.documents import NormalizedBox
from careevidence.domain.fhir import FhirReference
from careevidence.domain.validation import (
    require,
    require_aware,
    require_domain_id,
    require_sha256,
)

_JSON_POINTER = re.compile(r"(?:/(?:[^~/]|~[01])*)+")


@dataclass(frozen=True, slots=True)
class PageLocator:
    """Exact text on a page, or inside one table cell given as ``(row, column)``."""

    page: int
    box: NormalizedBox
    quote: str = field(repr=False)
    span_start: int
    span_end: int
    cell: tuple[int, int] | None = None

    def __post_init__(self) -> None:
        require(self.page >= 1, "Page numbers start at 1.")
        require(bool(self.quote.strip()), "Evidence quote is mandatory.")
        require(
            self.span_start >= 0 and self.span_end - self.span_start == len(self.quote),
            "Evidence span must match its quote.",
        )
        require(self.cell is None or min(self.cell) >= 0, "Cell position must not be negative.")

    def identity(self) -> list[object]:
        cell = list(self.cell) if self.cell else None
        box = list(self.box.as_tuple())
        return ["page", self.page, box, self.quote, self.span_start, self.span_end, cell]


@dataclass(frozen=True, slots=True)
class FhirLocator:
    """Value inside one exact resource version."""

    reference: FhirReference
    json_pointer: str

    def __post_init__(self) -> None:
        require(self.reference.version is not None, "FHIR evidence must be version-specific.")
        require(_JSON_POINTER.fullmatch(self.json_pointer) is not None, "Invalid JSON pointer.")

    def identity(self) -> list[object]:
        return ["fhir", str(self.reference), self.json_pointer]


@dataclass(frozen=True, slots=True)
class PolicyLocator:
    """Section of one fictional policy revision."""

    policy_id: str
    revision: str
    section: str
    effective_from: datetime

    def __post_init__(self) -> None:
        require(
            bool(self.policy_id and self.revision and self.section), "Policy locator is incomplete."
        )
        require_aware(self.effective_from, "effective_from")

    def identity(self) -> list[object]:
        effective = self.effective_from.isoformat()
        return ["policy", self.policy_id, self.revision, self.section, effective]


@dataclass(frozen=True, slots=True)
class CitedSource:
    """What a source says now at the cited place, with the facts a reader needs about it.

    A date or a title is None when the source does not say.
    """

    sha256: str
    quote: str = field(repr=False)
    title: str | None = field(default=None, repr=False)
    recorded_at: datetime | None = None
    effective_at: datetime | None = None
    supersedes: str | None = None

    def __post_init__(self) -> None:
        require_sha256(self.sha256)
        require(bool(self.quote.strip()), "Evidence quote is mandatory.")


@dataclass(frozen=True, slots=True)
class EvidenceRef:
    """Citable evidence. Its ID is computed from source and location, never supplied."""

    tenant_id: str
    patient_id: str
    source_id: str
    source_version: str
    source_sha256: str
    locator: PageLocator | FhirLocator | PolicyLocator

    def __post_init__(self) -> None:
        for value in (self.tenant_id, self.patient_id, self.source_id):
            require_domain_id(value)
        require(bool(self.source_version), "Source version is mandatory.")
        require_sha256(self.source_sha256)

    @property
    def evidence_id(self) -> str:
        """Stable ID that changes with any part of the source or the location."""
        material = [
            self.tenant_id,
            self.patient_id,
            self.source_id,
            self.source_version,
            self.source_sha256,
            self.locator.identity(),
        ]
        canonical = json.dumps(material, separators=(",", ":"), ensure_ascii=True)
        return f"ev_{hashlib.sha256(canonical.encode()).hexdigest()[:40]}"
