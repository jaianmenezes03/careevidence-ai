"""Turn committed outbox events into workflows, and repair what a crash left between the two.

No step holds a database lock while it talks to the workflow engine. Every step can be repeated,
so a crash at any point, or two dispatchers at once, still end in one workflow per event.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from careevidence.domain.ingestion_runs import (
    IngestionRequest,
    IngestionRunStatus,
    PendingIngestion,
    WorkflowState,
)
from careevidence.domain.ports import IngestionRunStore, WorkflowStarterPort

PAGE_SIZE = 100

_FINAL_STATUS = {
    WorkflowState.COMPLETED: IngestionRunStatus.SUCCEEDED,
    WorkflowState.FAILED: IngestionRunStatus.FAILED,
    WorkflowState.CANCELED: IngestionRunStatus.CANCELED,
}


@dataclass(slots=True)
class DispatchReport:
    """``waiting`` events stay pending because the same document version is being ingested."""

    accepted: int = 0
    waiting: int = 0
    unreadable: int = 0


@dataclass(slots=True)
class ReconcileReport:
    restarted: int = 0
    finished: int = 0


class DispatchOutboxUseCase:
    """Start one workflow for each pending event."""

    def __init__(self, store: IngestionRunStore, starter: WorkflowStarterPort) -> None:
        self._store = store
        self._starter = starter

    async def execute(self) -> DispatchReport:
        """Go once through the pending events. An unreachable engine ends the pass with its error,
        and the events that were not accepted stay pending."""
        report = DispatchReport()
        for event in self._pending():
            if event.request is None:
                report.unreadable += 1
            elif await self._dispatch(event.request):
                report.accepted += 1
            else:
                report.waiting += 1
        return report

    async def _dispatch(self, request: IngestionRequest) -> bool:
        status = self._store.claim(request)
        if status is None:
            return False
        # A run that already ended must not start again after the engine forgets it.
        if not status.is_final:
            await self._starter.start(request)
        self._store.mark_accepted(request)
        return True

    def _pending(self) -> Iterator[PendingIngestion]:
        last: PendingIngestion | None = None
        while page := self._store.pending(last, PAGE_SIZE):
            yield from page
            last = page[-1]


class ReconcileRunsUseCase:
    """Compare the runs without a final state with the workflow engine."""

    def __init__(self, store: IngestionRunStore, starter: WorkflowStarterPort) -> None:
        self._store = store
        self._starter = starter

    async def execute(self) -> ReconcileReport:
        report = ReconcileReport()
        for request in self._active():
            state = await self._starter.state(request.run_id)
            if state is WorkflowState.MISSING:
                await self._starter.start(request)
                self._store.mark_accepted(request)
                report.restarted += 1
            elif state in _FINAL_STATUS:
                self._store.finish(request.run_id, _FINAL_STATUS[state])
                report.finished += 1
        return report

    def _active(self) -> Iterator[IngestionRequest]:
        last = ""
        while page := self._store.active(last, PAGE_SIZE):
            yield from page
            last = page[-1].run_id
