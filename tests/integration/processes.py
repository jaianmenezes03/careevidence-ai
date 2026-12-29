"""Real worker processes and the local Temporal server, for the live suites."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from types import TracebackType
from typing import Any, Self

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ("compose", "--profile", "temporal")
SERVICES = ("temporal-postgres", "temporal")
WAIT_SECONDS = 90.0


class WorkerProcess:
    """A real worker process whose log is the record of the work it did."""

    def __init__(self, module: str, log: Path, *arguments: str, **environment: str) -> None:
        self._log = log
        with log.open("wb") as output:
            self._process = subprocess.Popen(  # noqa: S603
                [sys.executable, "-m", module, *arguments],
                cwd=ROOT,
                env={**os.environ, **environment},
                stdout=output,
                stderr=subprocess.STDOUT,
            )

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        _type: type[BaseException] | None,
        _error: BaseException | None,
        _traceback: TracebackType | None,
    ) -> None:
        self.kill()

    @property
    def is_running(self) -> bool:
        return self._process.poll() is None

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


async def until(condition: Callable[[], Awaitable[bool]], what: str) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while not await condition():
        assert time.monotonic() < deadline, f"Timed out waiting until {what}"
        await asyncio.sleep(0.2)


def docker(*arguments: str) -> str:
    client = shutil.which("docker")
    assert client, "docker is not on the PATH"
    return subprocess.run(  # noqa: S603
        [client, *arguments], cwd=ROOT, check=True, capture_output=True, text=True, timeout=90
    ).stdout.strip()


def restart_temporal() -> None:
    """Restart the server and its PostgreSQL, and prove that it really happened."""
    before = _started_at()
    docker(*COMPOSE, "restart", "--timeout", "10", *SERVICES)
    after = _started_at()
    assert all(after[name] != before[name] for name in SERVICES)


def _started_at() -> dict[str, str]:
    times = {}
    for name in SERVICES:
        container = docker(*COMPOSE, "ps", "--quiet", name)
        times[name] = docker("inspect", "--format", "{{.State.StartedAt}}", container)
    return times
