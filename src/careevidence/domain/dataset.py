"""Case oracle and dataset split records, kept apart from searchable content."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from careevidence.domain.entities import RequirementStatus
from careevidence.domain.fhir import FhirReference
from careevidence.domain.validation import require, require_aware


class DatasetSplit(StrEnum):
    """Dataset partitions; selection and confirmation follow ADR-013."""

    TRAIN = "train"
    SELECTION = "selection"
    CONFIRMATION = "confirmation"
    TEST = "test"


@dataclass(frozen=True, slots=True)
class GoldEvidence:
    """Exact location of supporting evidence inside one resource version."""

    evidence_id: str
    reference: FhirReference
    json_path: str

    def __post_init__(self) -> None:
        require(self.reference.version is not None, "Gold evidence must be version-specific.")
        require(self.json_path.startswith("$."), "Gold evidence needs a JSON path.")


@dataclass(frozen=True, slots=True)
class ExpectedRequirement:
    """Oracle label for one requirement, consistent with its evidence."""

    requirement_id: str
    status: RequirementStatus
    gold_evidence: tuple[GoldEvidence, ...] = ()

    def __post_init__(self) -> None:
        ids = {e.evidence_id for e in self.gold_evidence}
        sources = {e.reference.unversioned() for e in self.gold_evidence}
        require(len(ids) == len(self.gold_evidence), "Evidence IDs must be unique.")
        if self.status is RequirementStatus.PRESENT:
            require(bool(ids), "PRESENT requires evidence.")
        elif self.status is RequirementStatus.MISSING:
            require(not ids, "MISSING cannot cite evidence.")
        elif self.status is RequirementStatus.CONTRADICTORY:
            require(
                len(ids) >= 2 and len(sources) >= 2,
                "CONTRADICTORY requires at least 2 evidence IDs from 2 sources.",
            )


@dataclass(frozen=True, slots=True)
class OracleCase:
    """Ground truth for one synthetic request.

    ``must_abstain`` is None in a dataset that does not say it, as in H1.
    """

    case_id: str
    tenant_id: str
    patient_id: str
    request_id: str
    policy_id: str
    policy_revision: str | None
    as_of: datetime
    template_family: str
    source_group_id: str
    split: DatasetSplit
    expected: tuple[ExpectedRequirement, ...]
    slice_tags: tuple[str, ...] = ()
    must_abstain: bool | None = None

    def __post_init__(self) -> None:
        require_aware(self.as_of, "as_of")
        ids = [e.requirement_id for e in self.expected]
        require(len(ids) == len(set(ids)), "Requirement IDs must be unique.")
        require(
            not (self.must_abstain and ids), "A case that must abstain has no expected requirement."
        )
        require(
            self.must_abstain is not False or self.policy_revision is not None,
            "A case without an applicable policy revision must abstain.",
        )
