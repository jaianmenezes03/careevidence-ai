"""H0 worker process heartbeat skeleton (no external broker required in test profile)."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from datetime import UTC, datetime

from careevidence.adapters.config import Settings
from careevidence.telemetry.logging import configure_logging, get_logger


@dataclass(frozen=True, slots=True)
class WorkerHeartbeat:
    """Structured worker readiness metadata."""

    worker_name: str
    profile: str
    status: str
    checked_at: datetime


def build_worker_heartbeat(settings: Settings) -> WorkerHeartbeat:
    """Construct and log an H0 worker heartbeat."""
    logger = get_logger("careevidence.workers")
    hb = WorkerHeartbeat(
        worker_name="careevidence-worker-h0",
        profile=settings.profile.value,
        status="idle_ready",
        checked_at=datetime.now(tz=UTC),
    )
    logger.info("worker_heartbeat", worker=hb.worker_name, profile=hb.profile, status=hb.status)
    return hb


def main() -> None:
    """CLI entrypoint for the H0 worker skeleton."""
    settings = Settings()
    configure_logging(level=settings.log_level, json_logs=settings.log_json)
    hb = build_worker_heartbeat(settings)
    sys.stdout.write(
        json.dumps(
            {
                "worker_name": hb.worker_name,
                "profile": hb.profile,
                "status": hb.status,
                "checked_at": hb.checked_at.isoformat(),
            },
            sort_keys=True,
        )
        + "\n"
    )
