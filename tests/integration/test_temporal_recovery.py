"""Recovery proof on the real Temporal server. An unreachable server is a failure, never a skip.

Run it with ``uv run poe temporal-up`` and ``uv run poe test-temporal``. One test restarts the
server and its PostgreSQL, so nothing else may use the local server meanwhile.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from temporalio.client import Client, WorkflowHandle
from temporalio.service import RPCError
from temporalio.testing import TimeSkipper
from temporalio.worker import Replayer

from careevidence.adapters.config import Settings
from careevidence.workers.temporal import build_worker, connect
from careevidence.workflows.platform_probe import (
    COMMAND_DEADLINE,
    PlatformProbeWorkflow,
    ProbeRequest,
    ProbeStage,
    ProbeStatus,
)

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ("compose", "--profile", "temporal")
SERVICES = ("temporal-postgres", "temporal")
WAIT_SECONDS = 90.0
Handle = WorkflowHandle[PlatformProbeWorkflow, ProbeStatus]


class WorkerProcess:
    """A real worker process whose log is the record of the work it did."""

    def __init__(self, task_queue: str, log: Path) -> None:
        self._log = log
        with log.open("wb") as output:
            self._process = subprocess.Popen(
                [sys.executable, "-m", "careevidence.workers.temporal"],
                cwd=ROOT,
                env={**os.environ, "CAREEVIDENCE_TEMPORAL_TASK_QUEUE": task_queue},
                stdout=output,
                stderr=subprocess.STDOUT,
            )

    def kill(self) -> None:
        """End the process at once, with no chance to finish or report anything."""
        self._process.kill()
        self._process.wait(timeout=10)

    def output(self) -> str:
        return self._log.read_text(encoding="utf-8")

    def events(self, name: str) -> list[dict[str, Any]]:
        # The last line may still be half written.
        lines = self.output().split("\n")[:-1]
        records = [json.loads(line) for line in lines if line.startswith("{")]
        return [record for record in records if record["event"] == name]

    def steps(self) -> list[tuple[str, int]]:
        return [(event["step"], event["attempt"]) for event in self.events("probe_step")]


@contextmanager
def _worker(task_queue: str, log: Path) -> Iterator[WorkerProcess]:
    worker = WorkerProcess(task_queue, log)
    try:
        yield worker
    finally:
        worker.kill()


async def _until(condition: Callable[[], Awaitable[bool]], what: str) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while not await condition():
        assert time.monotonic() < deadline, f"Timed out waiting until {what}"
        await asyncio.sleep(0.2)


async def _started(worker: WorkerProcess) -> None:
    async def ready() -> bool:
        return bool(worker.events("temporal_worker_started"))

    await _until(ready, "the worker starts")


async def _waiting(handle: Handle) -> None:
    async def waiting() -> bool:
        try:
            status = await handle.query(
                PlatformProbeWorkflow.status, rpc_timeout=timedelta(seconds=5)
            )
        except RPCError:  # The server is still starting.
            return False
        return status.stage is ProbeStage.WAITING

    await _until(waiting, "the workflow waits for commands")


async def _start(client: Client, probe_id: str, **options: Any) -> Handle:
    return await client.start_workflow(
        PlatformProbeWorkflow.run,
        ProbeRequest(probe_id, **options),
        id=probe_id,
        task_queue=probe_id,
    )


async def _result(handle: Handle) -> ProbeStatus:
    return await asyncio.wait_for(handle.result(), WAIT_SECONDS)


@pytest.fixture
def probe_id() -> str:
    return f"platform-probe-{uuid4()}"


def test_failed_step_retries_and_a_repeated_signal_counts_once(
    probe_id: str, tmp_path: Path
) -> None:
    async def scenario(worker: WorkerProcess) -> None:
        client = await connect(Settings(), role="test")
        handle = await _start(client, probe_id, failures_before_success=2, commands_expected=2)
        await _waiting(handle)

        for _ in range(2):
            await handle.signal(PlatformProbeWorkflow.submit_command, "command-1")
        repeated = await handle.query(PlatformProbeWorkflow.status)
        assert repeated == ProbeStatus(ProbeStage.WAITING, ["command-1"])

        await handle.signal(PlatformProbeWorkflow.submit_command, "command-2")
        assert await _result(handle) == ProbeStatus(
            ProbeStage.COMPLETED, ["command-1", "command-2"]
        )
        assert worker.steps() == [
            ("prepare_probe", 1),
            ("run_unstable_step", 1),
            ("run_unstable_step", 2),
            ("run_unstable_step", 3),
            ("finish_probe", 1),
        ]
        assert "Traceback" not in worker.output()
        await Replayer(workflows=[PlatformProbeWorkflow]).replay_workflow(
            await handle.fetch_history()
        )

    with _worker(probe_id, tmp_path / "worker.log") as worker:
        asyncio.run(scenario(worker))


def test_new_worker_finishes_after_the_first_one_is_killed(probe_id: str, tmp_path: Path) -> None:
    async def scenario(first: WorkerProcess) -> None:
        client = await connect(Settings(), role="test")
        handle = await _start(client, probe_id, failures_before_success=2)

        async def failed_once() -> bool:
            return ("run_unstable_step", 1) in first.steps()

        await _until(failed_once, "the unstable step fails once")
        first.kill()
        before = first.steps()

        with _worker(probe_id, tmp_path / "second.log") as second:
            await handle.signal(PlatformProbeWorkflow.submit_command, "command-1")
            assert (await _result(handle)).stage is ProbeStage.COMPLETED
            after = second.steps()

        assert before[0] == ("prepare_probe", 1)
        assert after, "the second worker did no work"
        assert before + after == [
            ("prepare_probe", 1),
            ("run_unstable_step", 1),
            ("run_unstable_step", 2),
            ("run_unstable_step", 3),
            ("finish_probe", 1),
        ]

    with _worker(probe_id, tmp_path / "first.log") as first:
        asyncio.run(scenario(first))


def test_72_hour_deadline_expires_without_waiting_for_it(probe_id: str) -> None:
    async def scenario() -> None:
        client = TimeSkipper(await connect(Settings(), role="test")).client
        async with build_worker(client, probe_id):
            handle = await _start(client, probe_id)
            started = time.monotonic()
            assert (await _result(handle)).stage is ProbeStage.EXPIRED
            assert time.monotonic() - started < WAIT_SECONDS

        run = await handle.describe()
        assert run.close_time is not None
        assert run.close_time - run.start_time >= COMMAND_DEADLINE

    asyncio.run(scenario())


def test_waiting_workflow_continues_after_the_server_and_database_restart(
    probe_id: str, tmp_path: Path
) -> None:
    async def scenario(worker: WorkerProcess) -> None:
        client = await connect(Settings(), role="test")
        handle = await _start(client, probe_id, commands_expected=2)
        await _waiting(handle)
        await handle.signal(PlatformProbeWorkflow.submit_command, "command-1")

        before = _started_at()
        _docker(*COMPOSE, "restart", "--timeout", "10", *SERVICES)
        after = _started_at()
        assert all(after[name] != before[name] for name in SERVICES)

        await _waiting(handle)
        await handle.signal(PlatformProbeWorkflow.submit_command, "command-2")
        assert await _result(handle) == ProbeStatus(
            ProbeStage.COMPLETED, ["command-1", "command-2"]
        )
        assert worker.steps() == [
            ("prepare_probe", 1),
            ("run_unstable_step", 1),
            ("finish_probe", 1),
        ]

    with _worker(probe_id, tmp_path / "worker.log") as worker:
        asyncio.run(scenario(worker))


def _docker(*arguments: str) -> str:
    docker = shutil.which("docker")
    assert docker, "docker is not on the PATH"
    return subprocess.run(  # noqa: S603
        [docker, *arguments], cwd=ROOT, check=True, capture_output=True, text=True, timeout=90
    ).stdout.strip()


def _started_at() -> dict[str, str]:
    """Start time of each container, to prove that the restart really happened."""
    times = {}
    for name in SERVICES:
        container = _docker(*COMPOSE, "ps", "--quiet", name)
        times[name] = _docker("inspect", "--format", "{{.State.StartedAt}}", container)
    return times
