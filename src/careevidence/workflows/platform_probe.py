"""Workflow that proves the durable platform: retry, timer, signal and recovery (ADR-027).

It has no business meaning. Requests and results hold opaque IDs only, because Temporal
stores them in the workflow history.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from careevidence.workflows.platform_probe_activities import (
        UnstableStep,
        finish_probe,
        prepare_probe,
        run_unstable_step,
    )

COMMAND_DEADLINE = timedelta(hours=72)
STEP_TIMEOUT = timedelta(seconds=10)
# Always bounded: the Temporal default retries forever.
STEP_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=2),
    backoff_coefficient=1.0,
    maximum_attempts=5,
)


class ProbeStage(StrEnum):
    RUNNING = "running"
    WAITING = "waiting"
    COMPLETED = "completed"
    EXPIRED = "expired"


@dataclass(frozen=True, slots=True)
class ProbeRequest:
    probe_id: str
    failures_before_success: int = 0
    pause_seconds: float = 1.0
    commands_expected: int = 1


@dataclass(frozen=True, slots=True)
class ProbeStatus:
    stage: ProbeStage
    commands: list[str]


@workflow.defn
class PlatformProbeWorkflow:
    """Prepare, retry an unstable step, pause, wait for distinct commands, finish."""

    def __init__(self) -> None:
        self._stage = ProbeStage.RUNNING
        self._commands: list[str] = []

    @workflow.signal
    def submit_command(self, command_id: str) -> None:
        """Record a command once. A redelivered command changes nothing."""
        if command_id not in self._commands:
            self._commands.append(command_id)

    @workflow.query
    def status(self) -> ProbeStatus:
        return ProbeStatus(stage=self._stage, commands=list(self._commands))

    @workflow.run
    async def run(self, request: ProbeRequest) -> ProbeStatus:
        await self.prepare(request)
        await self.retry_unstable_step(request)
        await workflow.sleep(request.pause_seconds)
        if not await self.commands_arrive(request):
            self._stage = ProbeStage.EXPIRED
            return self.status()
        await self.finish(request)
        self._stage = ProbeStage.COMPLETED
        return self.status()

    async def prepare(self, request: ProbeRequest) -> None:
        await workflow.execute_activity(
            prepare_probe,
            request.probe_id,
            start_to_close_timeout=STEP_TIMEOUT,
            retry_policy=STEP_RETRY,
        )

    async def retry_unstable_step(self, request: ProbeRequest) -> None:
        await workflow.execute_activity(
            run_unstable_step,
            UnstableStep(request.probe_id, request.failures_before_success),
            start_to_close_timeout=STEP_TIMEOUT,
            retry_policy=STEP_RETRY,
        )

    async def commands_arrive(self, request: ProbeRequest) -> bool:
        """Wait for the expected number of distinct commands, or for the deadline."""
        self._stage = ProbeStage.WAITING
        try:
            await workflow.wait_condition(
                lambda: len(self._commands) >= request.commands_expected,
                timeout=COMMAND_DEADLINE,
            )
        except TimeoutError:
            return False
        return True

    async def finish(self, request: ProbeRequest) -> None:
        await workflow.execute_activity(
            finish_probe,
            request.probe_id,
            start_to_close_timeout=STEP_TIMEOUT,
            retry_policy=STEP_RETRY,
        )
