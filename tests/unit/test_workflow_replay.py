"""Replay a history recorded on the real server against the current workflow code (ADR-027)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from temporalio import workflow
from temporalio.client import WorkflowHistory
from temporalio.worker import Replayer
from temporalio.workflow import NondeterminismError

from careevidence.adapters.temporal.starter import INGESTION_WORKFLOW
from careevidence.domain.ingestion_runs import IngestionRequest
from careevidence.workflows.document_ingestion import (
    DocumentIngestionWorkflow,
    IngestionOutcome,
)
from careevidence.workflows.platform_probe import (
    PlatformProbeWorkflow,
    ProbeRequest,
    ProbeStatus,
)

pytestmark = pytest.mark.unit

HISTORIES = Path(__file__).parents[1] / "fixtures/temporal"
HISTORY = (HISTORIES / "platform_probe.json").read_text(encoding="utf-8")
INGESTION_HISTORY = (HISTORIES / "document_ingestion.json").read_text(encoding="utf-8")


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


@workflow.defn(name="DocumentIngestionWorkflow")
class ChunksFirst(DocumentIngestionWorkflow):
    @workflow.run
    async def run(self, request: IngestionRequest) -> IngestionOutcome:
        await self.chunk(request)
        return await self.parse(request)


def _replay(definition: type, recorded: str = HISTORY) -> None:
    history = WorkflowHistory.from_json("recorded", recorded)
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


def test_the_ingestion_workflow_replays_its_saved_history() -> None:
    """The dispatcher started it by name, so this also proves that the name still matches."""
    assert f'"name": "{INGESTION_WORKFLOW}"' in INGESTION_HISTORY
    _replay(DocumentIngestionWorkflow, INGESTION_HISTORY)


def test_an_ingestion_that_chunks_before_it_parses_is_refused() -> None:
    with pytest.raises(NondeterminismError):
        _replay(ChunksFirst, INGESTION_HISTORY)


def _cancelled_while_parsing() -> str:
    """The saved history, changed so that a cancellation arrives and the parser still succeeds.

    A cancellation reaches the activity only with a heartbeat, so a short document can finish
    first. The live suites produce the same order on the real server.
    """
    saved: list[dict[str, Any]] = json.loads(INGESTION_HISTORY)["events"]
    started, task, parsed = saved[:6], saved[7:10], saved[6]
    events = [
        *started,
        _event("WORKFLOW_EXECUTION_CANCEL_REQUESTED"),
        *task,
        _event(
            "ACTIVITY_TASK_CANCEL_REQUESTED",
            scheduledEventId="5",
            workflowTaskCompletedEventId="10",
        ),
        parsed,
        *task,
        _event("WORKFLOW_EXECUTION_CANCELED", workflowTaskCompletedEventId="15"),
    ]
    events = json.loads(json.dumps(events))  # The repeated task needs its own copy.
    for number, event in enumerate(events, start=1):
        event["eventId"] = str(number)
    for first in (8, 13):
        task_ids = {"scheduledEventId": str(first), "startedEventId": str(first + 1)}
        events[first]["workflowTaskStartedEventAttributes"]["scheduledEventId"] = str(first)
        events[first + 1]["workflowTaskCompletedEventAttributes"].update(task_ids)
    return json.dumps({"events": events})


def _event(name: str, **attributes: str) -> dict[str, Any]:
    first, *rest = name.split("_")
    field = first.lower() + "".join(word.title() for word in rest) + "EventAttributes"
    return {
        "eventTime": "2026-12-29T12:06:31Z",
        "eventType": f"EVENT_TYPE_{name}",
        field: attributes,
    }


def test_a_cancellation_is_kept_when_the_parser_finishes_first() -> None:
    """The run ends as cancelled and does not go on to the chunks."""
    _replay(DocumentIngestionWorkflow, _cancelled_while_parsing())
