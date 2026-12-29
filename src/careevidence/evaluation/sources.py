"""The real sources that citations and scopes are compared with, whatever a candidate says."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from math import isclose

from pydantic import JsonValue

from careevidence.domain.documents import NormalizedBox, ParsedDocument
from careevidence.domain.fhir import FhirReference
from careevidence.domain.validation import require, require_aware, require_sha256
from careevidence.evaluation.contracts import (
    Evidence,
    FhirLocation,
    PageLocation,
    PolicyLocation,
)

_ARRAY_INDEX = re.compile(r"0|[1-9][0-9]*")
_POINTER = re.compile(r"(?:/(?:[^~/]|~[01])*)+")


@dataclass(frozen=True, slots=True)
class Owner:
    """Who a source belongs to. A policy has no tenant, a shared record has no patient."""

    tenant_id: str | None = None
    patient_id: str | None = None

    def __post_init__(self) -> None:
        require(self.tenant_id is not None or self.patient_id is None, "A patient needs a tenant.")


@dataclass(frozen=True, slots=True)
class FhirContent:
    """One exact resource version."""

    reference: FhirReference
    body: Mapping[str, JsonValue] = field(repr=False)

    def __post_init__(self) -> None:
        require(self.reference.version is not None, "A FHIR source must be version-specific.")


@dataclass(frozen=True, slots=True)
class PolicyContent:
    """One section of one policy revision."""

    policy_id: str
    revision: str
    section: str
    effective_from: datetime | None

    def __post_init__(self) -> None:
        if self.effective_from is not None:
            require_aware(self.effective_from, "effective_from")


@dataclass(frozen=True, slots=True)
class Source:
    """One version of a source, with its owner, its hash and its content.

    A policy takes its dates from its revisions. Any other source without a recording date
    counts as unknown, never as valid.
    """

    source_id: str
    version: str
    sha256: str
    owner: Owner
    content: ParsedDocument | FhirContent | PolicyContent
    recorded_at: datetime | None = None
    effective_at: datetime | None = None

    def __post_init__(self) -> None:
        require(bool(self.source_id and self.version), "A source needs an ID and a version.")
        require_sha256(self.sha256)
        if self.recorded_at is not None:
            require_aware(self.recorded_at, "recorded_at")
        if self.effective_at is not None:
            require_aware(self.effective_at, "effective_at")


class SourceCatalog:
    """Every source of a dataset, other tenants included, so a leak can be recognized."""

    def __init__(self, sources: Iterable[Source]) -> None:
        self._by_id: dict[str, list[Source]] = {}
        self._owner_by_name: dict[str, Owner] = {}
        for source in sources:
            self._by_id.setdefault(source.source_id, []).append(source)
            self._name(source.source_id, source.owner)
            if isinstance(source.content, FhirContent):
                self._name(str(source.content.reference), source.owner)
                self._name(str(source.content.reference.unversioned()), source.owner)
        owners = set(self._owner_by_name.values())
        self.tenants = frozenset(o.tenant_id for o in owners if o.tenant_id is not None)
        self.patients = frozenset(o.patient_id for o in owners if o.patient_id is not None)

    def _name(self, name: str, owner: Owner) -> None:
        known = self._owner_by_name.setdefault(name, owner)
        require(known == owner, "One source cannot have two owners.")

    def versions_of(self, source_id: str) -> tuple[Source, ...]:
        return tuple(self._by_id.get(source_id, ()))

    def owner_named(self, name: str) -> Owner | None:
        """Find the owner of a source by its ID or its FHIR reference."""
        return self._owner_by_name.get(name)

    def owner_of(self, evidence: Evidence) -> Owner | None:
        """Give the real owner, or None when the ID and the location name no single source."""
        return next(
            (s.owner for s in self.versions_of(evidence.source_id) if _same_source(s, evidence)),
            None,
        )


def _same_source(source: Source, evidence: Evidence) -> bool:
    """Compare what the location names, without its version or its position."""
    location, content = evidence.location, source.content
    if isinstance(location, FhirLocation):
        return isinstance(content, FhirContent) and (
            location.reference.split("/_history/")[0] == str(content.reference.unversioned())
        )
    if isinstance(location, PolicyLocation):
        return isinstance(content, PolicyContent) and location.policy_id == content.policy_id
    return isinstance(content, ParsedDocument)


def texts_at(document: ParsedDocument, location: PageLocation) -> tuple[str, ...]:
    """Give the text of every block, or table cell, with this page and box."""
    blocks = [block for block in document.blocks if block.page == location.page]
    if location.cell is None:
        return tuple(b.text for b in blocks if _same_box(b.box, location.box))
    return tuple(
        cell.text
        for block in blocks
        for cell in block.cells
        if (cell.row, cell.column) == location.cell and _same_box(cell.box, location.box)
    )


def has_value_at(body: Mapping[str, JsonValue], pointer: str) -> bool:
    """Follow a JSON pointer (RFC 6901). The whole resource is not an exact location."""
    if _POINTER.fullmatch(pointer) is None:
        return False
    value: object = body
    for token in pointer.split("/")[1:]:
        key = token.replace("~1", "/").replace("~0", "~")
        if isinstance(value, Mapping) and key in value:
            value = value[key]
        elif isinstance(value, list) and _ARRAY_INDEX.fullmatch(key) and int(key) < len(value):
            value = value[int(key)]
        else:
            return False
    return True


def _same_box(box: NormalizedBox, reported: tuple[float, float, float, float]) -> bool:
    return all(isclose(a, b, abs_tol=1e-9) for a, b in zip(box.as_tuple(), reported, strict=True))
