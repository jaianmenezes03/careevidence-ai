"""Offline tests of the Temporal worker process and of the probe steps."""

from __future__ import annotations

import asyncio
import json
import logging
import signal
from dataclasses import replace
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from temporalio.client import Client
from temporalio.exceptions import ApplicationError
from temporalio.testing import ActivityEnvironment

from careevidence.adapters.config import Settings
from careevidence.telemetry.logging import configure_logging, route_temporal_logs
from careevidence.workers import temporal
from careevidence.workflows.platform_probe import (
    COMMAND_DEADLINE,
    STEP_RETRY,
    PlatformProbeWorkflow,
)
from careevidence.workflows.platform_probe_activities import UnstableStep, run_unstable_step

pytestmark = pytest.mark.unit


def test_unreachable_server_ends_the_worker_with_an_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def refuse(*_args: object, **_kwargs: object) -> Client:
        raise RuntimeError("Failed client connect")

    monkeypatch.setattr(Client, "connect", refuse)
    monkeypatch.setattr(temporal, "_stop_on_signals", lambda _stop: None)
    configure_logging()

    assert asyncio.run(temporal.run_worker(Settings())) == 1

    event = json.loads(capsys.readouterr().out)
    assert event["event"] == "temporal_unreachable"


def test_worker_identity_does_not_reveal_the_host(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    async def capture(address: str, **options: object) -> None:
        seen.update(options, address=address)

    monkeypatch.setattr(Client, "connect", capture)
    asyncio.run(temporal.connect(Settings(temporal_namespace="probe")))

    assert seen["address"] == "127.0.0.1:7233"
    assert seen["namespace"] == "probe"
    assert str(seen["identity"]).startswith("careevidence-worker-")


def test_termination_signal_asks_the_worker_to_stop() -> None:
    async def scenario() -> None:
        stop = asyncio.Event()
        temporal._stop_on_signals(stop)
        signal.raise_signal(signal.SIGTERM)
        await asyncio.wait_for(stop.wait(), timeout=5)

    previous = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        asyncio.run(scenario())
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def test_sdk_logs_keep_the_error_type_and_drop_its_text(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    sdk = logging.getLogger("temporalio")
    monkeypatch.setattr(sdk, "handlers", list(sdk.handlers))
    monkeypatch.setattr(sdk, "propagate", sdk.propagate)
    configure_logging()
    route_temporal_logs()

    try:
        raise ValueError("patient Maria Silva")
    except ValueError:
        logging.getLogger("temporalio.activity").warning("Activity failed", exc_info=True)

    output = capsys.readouterr()
    event = json.loads(output.out)
    assert (event["message"], event["error_type"]) == ("Activity failed", "ValueError")
    assert "Maria" not in output.out + output.err
    assert not caplog.records, "the record also reached the root logger"


def test_a_migration_in_the_same_process_does_not_silence_the_sdk_logs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Alembic configures logging, and by default that disables every existing logger."""
    root = Path(__file__).resolve().parents[2]
    sdk = logging.getLogger("temporalio.activity")
    monkeypatch.setattr(sdk, "disabled", False)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    config.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{tmp_path / 'logs.sqlite3'}")
    command.upgrade(config, "head")
    assert not sdk.disabled


def test_retries_are_bounded_and_the_wait_is_72_hours() -> None:
    assert STEP_RETRY.maximum_attempts == 5
    assert COMMAND_DEADLINE.total_seconds() == 72 * 3600


def test_repeated_command_is_recorded_once() -> None:
    probe = PlatformProbeWorkflow()
    for command_id in ("a", "a", "b", "a"):
        probe.submit_command(command_id)
    assert probe.status().commands == ["a", "b"]


def test_unstable_step_fails_only_the_planned_attempts() -> None:
    def attempt(number: int) -> None:
        environment = ActivityEnvironment()
        environment.info = replace(environment.info, attempt=number)
        asyncio.run(environment.run(run_unstable_step, UnstableStep("probe", 2)))

    for number in (1, 2):
        with pytest.raises(ApplicationError):
            attempt(number)
    attempt(3)
