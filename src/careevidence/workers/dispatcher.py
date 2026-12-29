"""Outbox dispatcher process. Start it with ``python -m careevidence.workers.dispatcher``.

``CAREEVIDENCE_DATABASE_URL`` must hold a login of the role ``careevidence_dispatcher``.
"""

from __future__ import annotations

import asyncio
import sys
import time
from datetime import UTC, datetime

from careevidence.adapters.config import Settings
from careevidence.adapters.ingestion_runs import open_ingestion_run_store
from careevidence.adapters.temporal import TemporalWorkflowStarter
from careevidence.application.dispatch import DispatchOutboxUseCase, ReconcileRunsUseCase
from careevidence.domain.errors import UpstreamError
from careevidence.telemetry.logging import configure_logging, get_logger, route_temporal_logs
from careevidence.workers.temporal import connect, stop_on_signals

DISPATCH_SECONDS = 1.0
RECONCILE_SECONDS = 60.0


class _SystemClock:
    def now_utc(self) -> datetime:
        return datetime.now(UTC)


async def run_until_stopped(
    dispatch: DispatchOutboxUseCase,
    reconcile: ReconcileRunsUseCase,
    stop: asyncio.Event,
    *,
    dispatch_seconds: float = DISPATCH_SECONDS,
    reconcile_seconds: float = RECONCILE_SECONDS,
) -> None:
    """Dispatch often and reconcile rarely. An outage is logged and tried again later."""
    logger = get_logger("careevidence.workers")
    next_reconcile = time.monotonic()
    while not stop.is_set():
        try:
            sent = await dispatch.execute()
            if sent.accepted or sent.unreadable:
                logger.info(
                    "outbox_dispatched",
                    accepted=sent.accepted,
                    waiting=sent.waiting,
                    unreadable=sent.unreadable,
                )
            if time.monotonic() >= next_reconcile:
                next_reconcile = time.monotonic() + reconcile_seconds
                repaired = await reconcile.execute()
                if repaired.restarted or repaired.finished:
                    logger.info(
                        "ingestion_runs_reconciled",
                        restarted=repaired.restarted,
                        finished=repaired.finished,
                    )
        except UpstreamError as error:
            logger.warning("outbox_dispatch_interrupted", reason=error.code)
        try:
            await asyncio.wait_for(stop.wait(), dispatch_seconds)
        except TimeoutError:
            continue


async def run_dispatcher(settings: Settings) -> int:
    """Run until asked to stop. Return the process exit code."""
    logger = get_logger("careevidence.workers")
    stop = asyncio.Event()
    stop_on_signals(stop)
    try:
        store = open_ingestion_run_store(settings.database_url, _SystemClock())
        client = await connect(settings, role="dispatcher")
    except (RuntimeError, UpstreamError) as error:
        logger.error("dispatcher_cannot_start", error_type=type(error).__name__)
        return 1
    starter = TemporalWorkflowStarter(client, settings.temporal_task_queue)
    logger.info("dispatcher_started")
    await run_until_stopped(
        DispatchOutboxUseCase(store, starter), ReconcileRunsUseCase(store, starter), stop
    )
    logger.info("dispatcher_stopped")
    return 0


def main() -> None:
    settings = Settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    route_temporal_logs()
    sys.exit(asyncio.run(run_dispatcher(settings)))


if __name__ == "__main__":
    main()
