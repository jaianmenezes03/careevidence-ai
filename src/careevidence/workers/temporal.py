"""Temporal worker process (ADR-027). Start one with ``careevidence-temporal-worker``."""

from __future__ import annotations

import asyncio
import os
import signal
import sys
from datetime import timedelta
from types import FrameType

from temporalio.client import Client
from temporalio.worker import Worker

from careevidence.adapters.config import Settings
from careevidence.telemetry.logging import configure_logging, get_logger, route_temporal_logs
from careevidence.workflows.platform_probe import PlatformProbeWorkflow
from careevidence.workflows.platform_probe_activities import (
    finish_probe,
    prepare_probe,
    run_unstable_step,
)

GRACEFUL_SHUTDOWN = timedelta(seconds=10)


async def connect(settings: Settings, *, role: str = "worker") -> Client:
    """Connect with our own identity: the SDK default puts the host name in every history."""
    return await Client.connect(
        settings.temporal_address,
        namespace=settings.temporal_namespace,
        identity=f"careevidence-{role}-{os.getpid()}",
    )


def build_worker(client: Client, task_queue: str) -> Worker:
    return Worker(
        client,
        task_queue=task_queue,
        workflows=[PlatformProbeWorkflow],
        activities=[prepare_probe, run_unstable_step, finish_probe],
        graceful_shutdown_timeout=GRACEFUL_SHUTDOWN,
    )


def _stop_on_signals(stop: asyncio.Event) -> None:
    """Use ``signal.signal``, because Windows event loops have no signal handlers."""
    loop = asyncio.get_running_loop()

    def request_stop(_signum: int, _frame: FrameType | None) -> None:
        loop.call_soon_threadsafe(stop.set)

    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, request_stop)


async def run_worker(settings: Settings) -> int:
    """Poll until asked to stop. Return the process exit code."""
    logger = get_logger("careevidence.workers")
    stop = asyncio.Event()
    _stop_on_signals(stop)
    try:
        client = await connect(settings)
    except RuntimeError:
        logger.error("temporal_unreachable", address=settings.temporal_address)
        return 1
    async with build_worker(client, settings.temporal_task_queue):
        logger.info("temporal_worker_started", task_queue=settings.temporal_task_queue)
        await stop.wait()
    logger.info("temporal_worker_stopped", task_queue=settings.temporal_task_queue)
    return 0


def main() -> None:
    settings = Settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    route_temporal_logs()
    sys.exit(asyncio.run(run_worker(settings)))


if __name__ == "__main__":
    main()
