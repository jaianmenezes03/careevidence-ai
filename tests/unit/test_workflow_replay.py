"""Replay a history recorded on the real server against the current workflow code (ADR-027)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from temporalio import workflow
from temporalio.client import WorkflowHistory
from temporalio.worker import Replayer
from temporalio.workflow import NondeterminismError

from careevidence.workflows.platform_probe import (
    PlatformProbeWorkflow,
    ProbeRequest,
    ProbeStatus,
)

pytestmark = pytest.mark.unit

HISTORY = (Path(__file__).parents[1] / "fixtures/temporal/platform_probe.json").read_text(
    encoding="utf-8"
)


@workflow.defn(name="PlatformProbeWorkflow")
class ActivitiesSwapped(PlatformProbeWorkflow):
    @workflow.run
    async def run(self, request: ProbeRequest) -> ProbeStatus:
        await self.retry_unstable_step(request)
        await self.prepare(request)
        return self.status()


@workflow.defn(name="PlatformProbeWorkflow")
class TimerFirst(PlatformProbeWorkflow):
    @workflow.run
    async def run(self, request: ProbeRequest) -> ProbeStatus:
        await workflow.sleep(request.pause_seconds)
        await self.prepare(request)
        return self.status()


def _replay(definition: type) -> None:
    history = WorkflowHistory.from_json("platform-probe", HISTORY)
    asyncio.run(Replayer(workflows=[definition]).replay_workflow(history))


def test_current_code_replays_the_saved_history() -> None:
    _replay(PlatformProbeWorkflow)


@pytest.mark.parametrize("changed", [ActivitiesSwapped, TimerFirst])
def test_changed_step_order_is_refused(changed: type) -> None:
    with pytest.raises(NondeterminismError):
        _replay(changed)


def test_saved_history_covers_retry_timer_and_repeated_signal() -> None:
    assert HISTORY.count('"EVENT_TYPE_WORKFLOW_EXECUTION_SIGNALED"') == 3
    assert HISTORY.count('"EVENT_TYPE_WORKFLOW_EXECUTION_COMPLETED"') == 1
    assert '"EVENT_TYPE_TIMER_FIRED"' in HISTORY
    assert "Planned probe failure" in HISTORY


def test_saved_history_holds_no_local_path_or_host_identity() -> None:
    assert "stackTrace" not in HISTORY
    assert "@" not in HISTORY
