"""Temporal validity: the revision and the evidence of a draft apply at the date asked for.

Only what the draft used is checked. The order of the checks, which decides the reason of an
item with several errors, is in ADR-036.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime

from careevidence.domain.dataset import DatasetSplit, OracleCase
from careevidence.domain.policy import PolicyFamily
from careevidence.domain.validation import require, require_aware
from careevidence.evaluation.contracts import (
    CandidateExecution,
    Draft,
    Evidence,
    ExecutionStatus,
    Finding,
    MetricResult,
    PolicyLocation,
    ResultStatus,
    Task,
)
from careevidence.evaluation.scorers.outcomes import (
    CANDIDATE_FAILED,
    OUTPUT_NOT_PARSED,
    NoScore,
    Score,
    Scorer,
)
from careevidence.evaluation.sources import SourceCatalog

type _Check = tuple[str, str | None]

_VALIDITY = Scorer("temporal.validity", {})
_NOTHING_USED = NoScore(ResultStatus.NOT_APPLICABLE, "nothing_used")
_MAX_ITEM_ID = 200


@dataclass(frozen=True, slots=True)
class CaseInstant:
    """The date one case asks about."""

    case_id: str
    split: DatasetSplit
    as_of: datetime

    def __post_init__(self) -> None:
        require_aware(self.as_of, "as_of")

    @classmethod
    def from_oracle(cls, case: OracleCase) -> CaseInstant:
        return cls(case.case_id, case.split, case.as_of)


def score_temporal(
    execution: CandidateExecution,
    instant: CaseInstant,
    policies: Iterable[PolicyFamily],
    catalog: SourceCatalog,
) -> MetricResult:
    """Score the claimed revision and every citation together."""
    require(
        (execution.case_id, execution.split) == (instant.case_id, instant.split),
        "The date belongs to another case or split.",
    )
    families = {family.policy_id: family for family in policies}
    return _VALIDITY.score_case(execution, _outcome(execution, instant.as_of, families, catalog))


def _outcome(
    execution: CandidateExecution,
    as_of: datetime,
    families: dict[str, PolicyFamily],
    catalog: SourceCatalog,
) -> Score | NoScore:
    if execution.status is ExecutionStatus.FAILED:
        return CANDIDATE_FAILED
    if execution.task is Task.DRAFT and execution.draft is None:
        return OUTPUT_NOT_PARSED
    checks = list(_checks(execution.draft, as_of, families, catalog)) if execution.draft else []
    if not checks:
        return _NOTHING_USED
    findings = [
        Finding(reason_code=reason, item_id=item_id[:_MAX_ITEM_ID])
        for item_id, reason in checks
        if reason is not None
    ]
    return Score.ratio(len(checks) - len(findings), len(checks), findings)


def _checks(
    draft: Draft, as_of: datetime, families: dict[str, PolicyFamily], catalog: SourceCatalog
) -> Iterator[_Check]:
    # A policy without a revision claims nothing about dates: it is how a draft reports a gap.
    if draft.policy_revision is not None:
        family = families.get(draft.policy_id) if draft.policy_id else None
        item_id = f"claim/{draft.policy_id or 'none'}/{draft.policy_revision}"
        yield item_id, _revision_error(family, draft.policy_revision, as_of)
    for citation in draft.citations:
        location = citation.location
        if isinstance(location, PolicyLocation):
            error = _revision_error(families.get(location.policy_id), location.revision, as_of)
        else:
            error = _evidence_error(citation, as_of, catalog)
        yield f"citation/{citation.evidence_id}", error


def _revision_error(family: PolicyFamily | None, name: str, as_of: datetime) -> str | None:
    if family is None:
        return "unknown_policy"
    claimed = next((r for r in family.revisions if r.revision == name), None)
    if claimed is None:
        return "unknown_revision"
    if claimed.effective_from is None:
        return "undated_revision"
    if claimed == family.resolve(as_of):
        return None
    return "revision_not_started" if as_of < claimed.effective_from else "revision_ended"


def _evidence_error(citation: Evidence, as_of: datetime, catalog: SourceCatalog) -> str | None:
    """Accept only the version that was current at the date asked for."""
    versions = catalog.versions_of(citation.source_id)
    cited = [s for s in versions if s.version == citation.source_version]
    if not cited:
        return "unknown_source"
    recorded = [s.recorded_at for s in versions if s.recorded_at is not None]
    if len(recorded) < len(versions):
        return "unknown_date"  # an undated version could be the current one
    cited_at = max(s.recorded_at for s in cited if s.recorded_at is not None)
    if cited_at > as_of:
        return "recorded_late"
    if any(s.effective_at is not None and s.effective_at > as_of for s in cited):
        return "not_yet_effective"
    return "superseded" if any(cited_at < other <= as_of for other in recorded) else None
