"""Bind a read to the run it was opened from, so its audit event names that run."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Annotated

from fastapi import Depends, Query, Request

from careevidence.api.identity import resolve_actor
from careevidence.application.cases import GetRunUseCase
from careevidence.domain.entities import ActorContext
from careevidence.domain.errors import NotFoundError


@dataclass(frozen=True, slots=True)
class RunScope:
    """Who reads, and in which run. ``run_id`` is None outside a run."""

    actor: ActorContext
    run_id: str | None


def _resolve(
    request: Request,
    run_id: Annotated[
        str | None,
        Query(
            min_length=1,
            max_length=64,
            description="The run this was opened from. The audit of that run then has this read,"
            " and only the patient of the run can be read.",
        ),
    ] = None,
) -> RunScope:
    """Limit the caller to the patient of the run.

    A run that the caller cannot open leaves no patient. So the read is refused and recorded like
    any other, and the answer does not say what was wrong. Its ID is text from the caller, so it
    stays out of the audit.
    """
    actor = resolve_actor(request)
    if run_id is None:
        return RunScope(actor, None)
    get_run: GetRunUseCase = request.app.state.get_run_use_case
    try:
        run, case = get_run.execute(actor, run_id)
    except NotFoundError:
        return RunScope(replace(actor, assigned_patient_ids=frozenset()), None)
    patient = frozenset({case.patient_id})
    return RunScope(replace(actor, assigned_patient_ids=patient), run.run_id)


type InRun = Annotated[RunScope, Depends(_resolve)]
