"""The inbox: the cases of a caller, with what their runs say about the work left."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from careevidence.domain.entities import (
    ActorContext,
    CaseRun,
    RequirementStatus,
    RunStatus,
    SyntheticCase,
)
from careevidence.domain.errors import NotFoundError
from careevidence.domain.ports import CaseRepository, RunRepository
from careevidence.domain.validation import require


class Queue(StrEnum):
    """Each case is in exactly one queue."""

    NEEDS_RUN = "needs_run"
    RUNNING = "running"
    NEEDS_EVIDENCE = "needs_evidence"
    AWAITING_REVIEW = "awaiting_review"
    CLOSED = "closed"


_QUEUES: Mapping[RunStatus | None, Queue] = {
    None: Queue.NEEDS_RUN,
    RunStatus.FAILED: Queue.NEEDS_RUN,
    RunStatus.CANCELLED: Queue.NEEDS_RUN,
    RunStatus.QUEUED: Queue.RUNNING,
    RunStatus.RUNNING: Queue.RUNNING,
    RunStatus.AWAITING_REVIEW: Queue.AWAITING_REVIEW,
    RunStatus.FINALIZED: Queue.CLOSED,
    RunStatus.REJECTED: Queue.CLOSED,
}
_LACKING = (RequirementStatus.MISSING, RequirementStatus.CONTRADICTORY)

type RequirementCounts = Mapping[RequirementStatus, int]


@dataclass(frozen=True, slots=True)
class CaseWork:
    """A case and its runs. ``requirements`` is None until a draft has checked them (H5)."""

    case: SyntheticCase
    latest_run: CaseRun | None = None
    draft_run: CaseRun | None = None
    requirements: RequirementCounts | None = None

    @property
    def queue(self) -> Queue:
        queue = _QUEUES[None if self.latest_run is None else self.latest_run.status]
        counts = self.requirements or {}
        if queue is Queue.AWAITING_REVIEW and any(counts.get(status) for status in _LACKING):
            return Queue.NEEDS_EVIDENCE
        return queue

    @property
    def updated_at(self) -> datetime:
        """When the case was requested or its latest run was created, the later of the two."""
        if self.latest_run is None:
            return self.case.created_at
        return max(self.case.created_at, self.latest_run.created_at)


class SortField(StrEnum):
    UPDATED_AT = "updated_at"
    CREATED_AT = "created_at"


@dataclass(frozen=True, slots=True)
class Position:
    """Where a page ended. The ID separates cases with the same date."""

    at: datetime
    case_id: str


@dataclass(frozen=True, slots=True)
class Order:
    """A total order: by one date, then always by growing case ID."""

    sort: SortField = SortField.UPDATED_AT
    descending: bool = True

    def position(self, work: CaseWork) -> Position:
        by_change = self.sort is SortField.UPDATED_AT
        return Position(work.updated_at if by_change else work.case.created_at, work.case.case_id)

    def arrange(self, work: Iterable[CaseWork]) -> list[CaseWork]:
        by_id = sorted(work, key=lambda item: item.case.case_id)
        return sorted(by_id, key=lambda item: self.position(item).at, reverse=self.descending)

    def is_after(self, work: CaseWork, last: Position) -> bool:
        here = self.position(work)
        if here.at == last.at:
            return here.case_id > last.case_id
        return (here.at < last.at) is self.descending


@dataclass(frozen=True, slots=True)
class WorklistQuery:
    """What a caller asks for. It narrows the authorized cases and never widens them."""

    queue: Queue | None = None
    policy_family: str | None = None
    order: Order = Order()
    after: Position | None = None
    limit: int = 100

    def __post_init__(self) -> None:
        require(self.limit >= 1, "A page needs at least one case.")


@dataclass(frozen=True, slots=True)
class Worklist:
    """One page. ``totals`` follow only the policy filter, ``policy_families`` follow none."""

    items: tuple[CaseWork, ...]
    next_after: Position | None
    totals: Mapping[Queue, int]
    policy_families: tuple[str, ...]


class ListWorklistUseCase:
    """List one page of the cases of the assigned patients."""

    def __init__(self, case_repo: CaseRepository, run_repo: RunRepository) -> None:
        self._case_repo = case_repo
        self._run_repo = run_repo

    def execute(self, actor: ActorContext, query: WorklistQuery) -> Worklist:
        visible = [
            case
            for case in self._case_repo.list_by_tenant(actor.tenant_id)
            if actor.can_access_patient(case.tenant_id, case.patient_id)
        ]
        chosen = [c for c in visible if query.policy_family in {None, c.policy_family}]
        work = _with_runs(self._run_repo, actor.tenant_id, chosen)
        found = [
            item
            for item in query.order.arrange(work)
            if query.queue in {None, item.queue}
            and (query.after is None or query.order.is_after(item, query.after))
        ]
        page = tuple(found[: query.limit])
        return Worklist(
            items=page,
            next_after=query.order.position(page[-1]) if len(found) > len(page) else None,
            totals=Counter(item.queue for item in work),
            policy_families=tuple(sorted({case.policy_family for case in visible})),
        )


class GetCaseWorkUseCase:
    """Fetch one case with its runs. A hidden case is like a case that does not exist."""

    def __init__(self, case_repo: CaseRepository, run_repo: RunRepository) -> None:
        self._case_repo = case_repo
        self._run_repo = run_repo

    def execute(self, actor: ActorContext, case_id: str) -> CaseWork:
        case = self._case_repo.get_by_id(tenant_id=actor.tenant_id, case_id=case_id)
        if case is None or not actor.can_access_patient(case.tenant_id, case.patient_id):
            raise NotFoundError("Case not found.")
        (work,) = _with_runs(self._run_repo, actor.tenant_id, [case])
        return work


def _with_runs(
    run_repo: RunRepository, tenant_id: str, cases: Iterable[SyntheticCase]
) -> list[CaseWork]:
    """Read the runs of all the cases at once."""
    by_id = {case.case_id: case for case in cases}
    latest: dict[str, CaseRun] = {}
    drafts: dict[str, CaseRun] = {}
    for run in run_repo.list_by_cases(tenant_id=tenant_id, case_ids=frozenset(by_id)):
        latest[run.case_id] = run
        if run.draft_revision > 0:
            drafts[run.case_id] = run
    return [CaseWork(case, latest.get(key), drafts.get(key)) for key, case in by_id.items()]
