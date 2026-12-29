"""Sub-questions, their date limits and the two possible results of the decomposition."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from careevidence.agents.graph.model import EdgeKind
from careevidence.domain.fhir import ResourceType
from careevidence.domain.validation import require, require_aware


class EvidenceSource(StrEnum):
    """Where an answer can come from."""

    FHIR = "fhir"  # fields of the structured records
    GRAPH = "graph"  # records linked to the request
    DOCUMENT_SEARCH = "document_search"  # text of the documents


# Document search needs the index of phase H3. Its questions stay in the plan, marked as
# unavailable, so what was not checked is never read as missing evidence.
AVAILABLE_SOURCES = frozenset({EvidenceSource.FHIR, EvidenceSource.GRAPH})


@dataclass(frozen=True, slots=True)
class DateLimit:
    """Closed interval for the effective date of a record. Both ends are accepted."""

    not_before: datetime | None
    not_after: datetime

    def __post_init__(self) -> None:
        require_aware(self.not_after, "not_after")
        if self.not_before is not None:
            require_aware(self.not_before, "not_before")
            require(self.not_before <= self.not_after, "A date limit must not be empty.")

    def allows(self, moment: datetime | None) -> bool:
        """A record without a date cannot prove that it is inside the limit."""
        if moment is None:
            return False
        return moment <= self.not_after and (self.not_before is None or self.not_before <= moment)


@dataclass(frozen=True, slots=True)
class SubQuestion:
    """One thing to look up for one requirement, in one source."""

    requirement_id: str
    description: str
    source: EvidenceSource
    record_type: ResourceType
    record_code: str | None
    date_limit: DateLimit | None
    active_on: date | None  # the period of the record must include this day
    signature_required: bool  # answered by the ``signed`` attribute, never by an edge
    edge_kinds: frozenset[EdgeKind]

    def __post_init__(self) -> None:
        require(
            bool(self.edge_kinds) == (self.source is EvidenceSource.GRAPH),
            "Only a graph question names edges, and it must name them.",
        )

    @property
    def is_available(self) -> bool:
        return self.source in AVAILABLE_SOURCES


@dataclass(frozen=True, slots=True)
class RequirementPlan:
    """Questions of the policy revision in force, in the order of its requirements."""

    policy_id: str
    revision: str
    questions: tuple[SubQuestion, ...]

    def __post_init__(self) -> None:
        require(bool(self.questions), "A plan needs at least one question.")


@dataclass(frozen=True, slots=True)
class NoEffectivePolicy:
    """No revision was in force at ``as_of``. This is not a plan with nothing to check."""

    policy_id: str
    as_of: datetime
    undated_revisions: tuple[str, ...]  # drafts, which a person may want to look at
