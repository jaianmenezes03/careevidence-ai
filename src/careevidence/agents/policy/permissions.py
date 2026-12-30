"""What the tools may do in one run for one caller. It only describes, and grants nothing.

The gateway decides again on every call (ADR-033), so this answer can get old.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from careevidence.agents.tools.aggregate_tool import GetAggregateMetrics
from careevidence.agents.tools.case_tools import (
    GetCaseGraph,
    GetPatientContext,
    GetPolicyRequirements,
)
from careevidence.agents.tools.definition import ToolDefinition
from careevidence.application.cases import GetRunUseCase
from careevidence.domain.entities import ActorContext, CaseRun, ReviewDecision, Role
from careevidence.domain.ports import ClockPort

# The same tools as ``build_case_tools``, which needs their sources to exist. A test compares both.
CASE_TOOLS: tuple[ToolDefinition, ...] = (
    GetPatientContext.definition,
    GetPolicyRequirements.definition,
    GetCaseGraph.definition,
)
# They have code, but no server offers them (ADR-033).
NOT_REGISTERED: tuple[ToolDefinition, ...] = (GetAggregateMetrics.definition,)


class ToolDenial(StrEnum):
    """Why a tool cannot be called. ``ROLE`` has the name that the gateway records."""

    ROLE = "role"
    NOT_REGISTERED = "not_registered"


class BlockedAction(StrEnum):
    """What no role, person or setting allows here. There is no code that does any of it."""

    SCOPE_EXPANSION = "scope_expansion"
    ACCESS_OTHER_PATIENT = "access_other_patient"
    CLINICAL_DECISION = "clinical_decision"
    EHR_WRITE = "ehr_write"
    PAYER_SUBMISSION = "payer_submission"
    BYPASS_HUMAN_REVIEW = "bypass_human_review"


@dataclass(frozen=True, slots=True)
class ToolPermission:
    """``denied`` is None when the caller may use the tool."""

    definition: ToolDefinition
    denied: ToolDenial | None


@dataclass(frozen=True, slots=True)
class RunPermissions:
    run: CaseRun
    observed_at: datetime
    roles: frozenset[Role]
    tools: tuple[ToolPermission, ...]
    human_only: tuple[ReviewDecision, ...] = tuple(ReviewDecision)
    always_blocked: tuple[BlockedAction, ...] = tuple(BlockedAction)


class ReadRunPermissionsUseCase:
    """Describe the permissions of the caller in a run that the caller may open."""

    def __init__(
        self,
        get_run: GetRunUseCase,
        clock: ClockPort,
        registered: tuple[ToolDefinition, ...] = CASE_TOOLS,
        not_registered: tuple[ToolDefinition, ...] = NOT_REGISTERED,
    ) -> None:
        self._get_run = get_run
        self._clock = clock
        self._registered = registered
        self._not_registered = not_registered

    def execute(self, actor: ActorContext, run_id: str) -> RunPermissions:
        run, _ = self._get_run.execute(actor, run_id)
        offered = [
            ToolPermission(tool, ToolDenial.ROLE if actor.roles.isdisjoint(tool.roles) else None)
            for tool in self._registered
        ]
        missing = [ToolPermission(tool, ToolDenial.NOT_REGISTERED) for tool in self._not_registered]
        return RunPermissions(run, self._clock.now_utc(), actor.roles, (*offered, *missing))
