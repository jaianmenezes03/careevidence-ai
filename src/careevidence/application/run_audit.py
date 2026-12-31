"""Read who read what in one run."""

from __future__ import annotations

from dataclasses import dataclass

from careevidence.application.audit import AuditedReader
from careevidence.domain.audit import AuditAction, AuditEvent, AuditFilter, AuditPosition
from careevidence.domain.entities import ActorContext, CaseRun, SyntheticCase
from careevidence.domain.errors import NotFoundError, UpstreamDataError, ValidationError
from careevidence.domain.ports import AuditTrailPort


@dataclass(frozen=True, slots=True)
class AuditPage:
    """The newest events first. ``next_after`` is None on the last page."""

    items: tuple[AuditEvent, ...]
    next_after: AuditPosition | None


class ReadRunAuditUseCase:
    """List the events of a run for whoever may open it. This read is recorded in the run too.

    Its own event is written after the page is read, so a page never shows itself, and it is
    newer than any cursor, so it never moves the next pages.
    """

    def __init__(self, trail: AuditTrailPort, reader: AuditedReader) -> None:
        self._trail = trail
        self._reader = reader

    def execute(
        self,
        actor: ActorContext,
        run: CaseRun,
        case: SyntheticCase,
        chosen: AuditFilter,
        after: AuditPosition | None,
        limit: int,
    ) -> AuditPage:
        def read() -> AuditPage:
            owned = (run.tenant_id, run.case_id) == (case.tenant_id, case.case_id)
            if not owned or not actor.can_access_patient(case.tenant_id, case.patient_id):
                raise NotFoundError
            try:
                found = self._trail.list_run(run.tenant_id, run.run_id, chosen, after, limit + 1)
            except (ValidationError, ValueError) as error:
                raise UpstreamDataError from error  # a stored event cannot be read
            items = found[:limit]
            more = len(found) > limit
            return AuditPage(items, AuditPosition.of(items[-1]) if more else None)

        return self._reader.read(actor, AuditAction.READ_AUDIT, run.run_id, read, run_id=run.run_id)
