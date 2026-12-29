"""Run blocking work inside an activity: heartbeats, cancellation and safe errors."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable

from temporalio import activity
from temporalio.exceptions import ApplicationError

from careevidence.domain.errors import CareEvidenceError
from careevidence.telemetry.logging import get_logger

HEARTBEAT_SECONDS = 5.0


async def run_blocking[T](work: Callable[[threading.Event], T]) -> T:
    """Run the work in a thread and send heartbeats until it ends.

    A cancellation sets the event given to the work, and is reported only when the work has
    really stopped, so nothing is left running behind a cancelled activity.
    """
    stop = threading.Event()
    task = asyncio.create_task(asyncio.to_thread(work, stop))
    try:
        while not task.done():
            activity.heartbeat()
            await asyncio.wait({task}, timeout=HEARTBEAT_SECONDS)
    finally:
        stop.set()
        await asyncio.wait({task})
        task.exception()  # Marks it as seen, or asyncio would log it with its text.
    return _result(task)


def _result[T](task: asyncio.Task[T]) -> T:
    """Return the result, or an error without its text.

    Temporal keeps the message of an error in the history, and that of an unexpected one may
    quote the document. Only a fixed code leaves the worker.
    """
    error = task.exception()
    if error is None:
        return task.result()
    code = error.code if isinstance(error, CareEvidenceError) else "unexpected_error"
    get_logger("careevidence.workers").warning(
        "activity_failed",
        step=activity.info().activity_type,
        reason=code,
        error=type(error).__name__,
    )
    raise ApplicationError(code, type=code) from None
