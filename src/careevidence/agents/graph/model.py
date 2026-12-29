"""Typed edges with provenance, and the graph of one case at one point in time (ADR-032)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from careevidence.domain.fhir import FhirReference, SourcePointer
from careevidence.domain.validation import require, require_aware, require_domain_id


class EdgeKind(StrEnum):
    """Closed set of relationships, named after the FHIR field that states them."""

    SUBJECT = "subject"
    BENEFICIARY = "beneficiary"
    ENCOUNTER = "encounter"
    REQUESTER = "requester"
    INSURANCE = "insurance"
    RESULT = "result"
    PERFORMER = "performer"
    SERVICE_PROVIDER = "service_provider"
    PAYOR = "payor"
    CUSTODIAN = "custodian"
    RELATED_REQUEST = "related_request"
    # The reader drops the field name, so these two cannot say more than "linked to".
    DOCUMENT_PRACTITIONER = "document_practitioner"  # author or authenticator, never a signature
    RELATED_DOCUMENT = "related_document"  # the relatesTo code is unknown


@dataclass(frozen=True, slots=True)
class Edge:
    """One relationship, stated by an exact version of its source record.

    ``target`` is the reference as written in the source. ``target_source`` is the version of
    the target known in the same case, or None when the target is outside that case.
    """

    tenant_id: str
    patient_id: str
    kind: EdgeKind
    source: SourcePointer
    target: FhirReference
    target_source: SourcePointer | None
    derivation_version: str

    def __post_init__(self) -> None:
        require_domain_id(self.tenant_id)
        require_domain_id(self.patient_id)
        require(bool(self.derivation_version), "Derivation version is mandatory.")
        if self.target_source is not None:
            found = self.target_source.reference
            require(
                found.unversioned() == self.target.unversioned()
                and self.target.version in {None, found.version},
                "The resolved record is not the target of the edge.",
            )

    @property
    def is_resolved(self) -> bool:
        return self.target_source is not None

    @property
    def edge_id(self) -> str:
        """Stable ID that changes with the scope, either record version or the derivation."""
        material = [
            self.tenant_id,
            self.patient_id,
            self.kind,
            _identity(self.source),
            str(self.target),
            None if self.target_source is None else _identity(self.target_source),
            self.derivation_version,
        ]
        canonical = json.dumps(material, separators=(",", ":"), ensure_ascii=True)
        return f"edge_{hashlib.sha256(canonical.encode()).hexdigest()[:40]}"


@dataclass(frozen=True, slots=True)
class CaseGraph:
    """Every relationship known for one request at ``as_of``."""

    tenant_id: str
    patient_id: str
    request: SourcePointer
    as_of: datetime
    edges: tuple[Edge, ...]

    def __post_init__(self) -> None:
        require_aware(self.as_of, "as_of")
        require(
            all(
                (edge.tenant_id, edge.patient_id) == (self.tenant_id, self.patient_id)
                for edge in self.edges
            ),
            "Edge belongs to another scope.",
        )
        ids = [edge.edge_id for edge in self.edges]
        require(len(ids) == len(set(ids)), "Edges must be unique.")


def _identity(pointer: SourcePointer) -> list[str | None]:
    effective = pointer.effective_at
    return [
        str(pointer.reference),
        pointer.source_system,
        pointer.content_sha256,
        pointer.recorded_at.astimezone(UTC).isoformat(),
        None if effective is None else effective.astimezone(UTC).isoformat(),
    ]
