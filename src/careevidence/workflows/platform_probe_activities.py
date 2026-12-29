"""Activities of the platform probe. Each one only logs, so repeated work can be counted.

They have different types on purpose. Replay compares activity types, not their arguments,
so two swapped calls of one generic activity would go unnoticed.
"""

from __future__ import annotations

from dataclasses import dataclass

from temporalio import activity
from temporalio.exceptions import ApplicationError

from careevidence.telemetry.logging import get_logger


@dataclass(frozen=True, slots=True)
class UnstableStep:
    probe_id: str
    failures_before_success: int


def _log_attempt(probe_id: str) -> int:
    info = activity.info()
    get_logger("careevidence.workflows").info(
        "probe_step", step=info.activity_type, probe_id=probe_id, attempt=info.attempt
    )
    return info.attempt


@activity.defn
async def prepare_probe(probe_id: str) -> None:
    _log_attempt(probe_id)


@activity.defn
async def run_unstable_step(step: UnstableStep) -> None:
    """Fail the first attempts, then succeed."""
    if _log_attempt(step.probe_id) <= step.failures_before_success:
        raise ApplicationError("Planned probe failure", type="PlannedProbeFailure")


@activity.defn
async def finish_probe(probe_id: str) -> None:
    _log_attempt(probe_id)
