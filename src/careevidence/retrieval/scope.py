"""Who and when a search is for, and which sources that search may return.

Patient records and public policies have separate source and scope types. A scope refuses
every source of the other kind.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from itertools import pairwise

from careevidence.domain.entities import ActorContext
from careevidence.domain.errors import NotFoundError
from careevidence.domain.fhir import FhirReference, FhirScope, SourcePointer
from careevidence.domain.policy import PolicyFamily
from careevidence.domain.validation import (
    require,
    require_aware,
    require_domain_id,
    require_sha256,
)

# Change it with the rules of ``visibility`` or of the filters that repeat them in an engine.
FILTER_VERSION = 1


class Visibility(StrEnum):
    """Answer of a scope about one source."""

    VISIBLE = "visible"
    UNDATED = "undated"  # in scope, but nobody knows when it takes effect
    OUT_OF_TIME = "out_of_time"
    FOREIGN = "foreign"


@dataclass(frozen=True, slots=True)
class PatientSource:
    """Exact document version a chunk came from, with what the filters need."""

    tenant_id: str
    patient_id: str
    pointer: SourcePointer
    document_type: str
    superseded_at: datetime | None = None
    encounters: frozenset[FhirReference] = frozenset()

    def __post_init__(self) -> None:
        require_domain_id(self.tenant_id)
        require_domain_id(self.patient_id)
        require(bool(self.document_type), "Document type is mandatory.")
        if self.superseded_at is not None:
            require_aware(self.superseded_at, "superseded_at")
            require(
                self.superseded_at >= self.pointer.recorded_at,
                "A version cannot be superseded before it was recorded.",
            )


@dataclass(frozen=True, slots=True)
class PolicySource:
    """One section of a fictional policy revision. It belongs to no patient."""

    policy_id: str
    revision: str
    section: str
    content_sha256: str
    effective_from: datetime | None
    effective_to: datetime | None = None

    def __post_init__(self) -> None:
        require(
            bool(self.policy_id and self.revision and self.section), "Policy source is incomplete."
        )
        require_sha256(self.content_sha256)
        for name in ("effective_from", "effective_to"):
            value = getattr(self, name)
            if value is not None:
                require_aware(value, name)


type Source = PatientSource | PolicySource


@dataclass(frozen=True, slots=True)
class PatientSearchScope:
    """One authorized patient at one point in time. Build it with :meth:`for_actor`."""

    patient: FhirScope
    as_of: datetime

    def __post_init__(self) -> None:
        require_aware(self.as_of, "as_of")

    @classmethod
    def for_actor(cls, actor: ActorContext, patient_id: str, as_of: datetime) -> PatientSearchScope:
        return cls(FhirScope.for_actor(actor, patient_id), as_of)

    def visibility(self, source: Source) -> Visibility:
        """Match ``FhirReadPort.list_documents``: newest version known, if already effective."""
        if not isinstance(source, PatientSource) or not self.patient.owns(
            source.tenant_id, source.patient_id
        ):
            return Visibility.FOREIGN
        known = source.pointer.recorded_at <= self.as_of and (
            source.superseded_at is None or self.as_of < source.superseded_at
        )
        effective_at = source.pointer.effective_at
        if not known or (effective_at is not None and effective_at > self.as_of):
            return Visibility.OUT_OF_TIME
        return Visibility.UNDATED if effective_at is None else Visibility.VISIBLE


@dataclass(frozen=True, slots=True)
class PolicySearchScope:
    """The one revision of a policy that applies at a point in time."""

    policy_id: str
    revision: str
    as_of: datetime

    def __post_init__(self) -> None:
        require(bool(self.policy_id and self.revision), "Policy scope is incomplete.")
        require_aware(self.as_of, "as_of")

    @classmethod
    def resolve(cls, family: PolicyFamily, as_of: datetime) -> PolicySearchScope:
        """Fail when no revision applies; the latest one is never assumed."""
        revision = family.resolve(as_of)
        if revision is None:
            raise NotFoundError
        return cls(family.policy_id, revision.revision, as_of)

    def visibility(self, source: Source) -> Visibility:
        if not isinstance(source, PolicySource) or source.policy_id != self.policy_id:
            return Visibility.FOREIGN
        if (
            source.revision != self.revision
            or source.effective_from is None
            or source.effective_from > self.as_of
            or (source.effective_to is not None and source.effective_to <= self.as_of)
        ):
            return Visibility.OUT_OF_TIME
        return Visibility.VISIBLE


type SearchScope = PatientSearchScope | PolicySearchScope


def _recency(pointer: SourcePointer) -> tuple[datetime, int, str]:
    """Same order as the FHIR reader: recorded time first, then version."""
    version = pointer.reference.version or ""
    return pointer.recorded_at, int(version) if version.isdecimal() else -1, version


def superseded_times(versions: Iterable[SourcePointer]) -> Mapping[FhirReference, datetime | None]:
    """Say when each version of one resource stopped being the newest known version.

    Versions recorded at the same instant are ordered by version number, as the FHIR reader
    does, so the older one is never visible.
    """
    ordered = sorted(versions, key=_recency)
    require(
        len({v.reference.unversioned() for v in ordered}) <= 1,
        "Versions belong to different resources.",
    )
    times: dict[FhirReference, datetime | None] = {
        older.reference: newer.recorded_at for older, newer in pairwise(ordered)
    }
    if ordered:
        times[ordered[-1].reference] = None
    require(len(times) == len(ordered), "Duplicate resource version.")
    return times
