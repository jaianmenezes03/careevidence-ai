"""Parts for a server on a developer machine, where no directory or audit service exists yet."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

from pydantic import BaseModel, ConfigDict, TypeAdapter
from pydantic import ValidationError as SchemaError

from careevidence.agents.policy.ports import AuditRecord, Subject
from careevidence.domain.entities import ActorContext, Role
from careevidence.domain.errors import ValidationError
from careevidence.domain.validation import require
from careevidence.telemetry.logging import get_logger


class SystemClock:
    def now_utc(self) -> datetime:
        return datetime.now(UTC)


class _Actor(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tenant_id: str
    actor_id: str
    roles: frozenset[Role]
    assigned_patient_ids: frozenset[str]


class FileActorDirectory:
    """Actors from a JSON file, read on every call, so an edit works at once."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._load()

    def find(self, subject: Subject) -> ActorContext | None:
        return self._load().get((subject.tenant_id, subject.actor_id))

    def _load(self) -> dict[tuple[str, str], ActorContext]:
        try:
            actors = TypeAdapter(tuple[_Actor, ...]).validate_json(self._path.read_bytes())
        except SchemaError:
            raise ValidationError("The actor directory file is invalid.") from None
        found = {
            (a.tenant_id, a.actor_id): ActorContext(
                a.actor_id, a.tenant_id, a.roles, a.assigned_patient_ids
            )
            for a in actors
        }
        require(len(found) == len(actors), "The actor directory repeats an actor.")
        return found


class FileAuditSink:
    """One JSON line for each decision, on disk before the call returns.

    Anyone who can write the file can change it, so this is not the durable audit of ADR-010.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = Lock()

    def write(self, record: AuditRecord) -> None:
        row = {**asdict(record), "recorded_at": record.recorded_at.isoformat()}
        with self._lock, self._path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(row, sort_keys=True) + "\n")
            file.flush()
            os.fsync(file.fileno())


class _TemplateForwarder(logging.Handler):
    """Log the fixed text of a library message, never its values or its traceback."""

    def emit(self, record: logging.LogRecord) -> None:
        error = record.exc_info[1] if record.exc_info else None
        get_logger(record.name).log(
            record.levelno,
            "library_log",
            source=record.name,
            message=record.msg if isinstance(record.msg, str) else type(record.msg).__name__,
            error_type=type(error).__name__ if error else None,
        )


def route_library_logs() -> None:
    """Stop the SDK and uvicorn from printing text of the model through standard logging."""
    for name in ("mcp", "uvicorn"):
        logger = logging.getLogger(name)
        logger.handlers = [_TemplateForwarder()]
        logger.setLevel(logging.WARNING)
        logger.propagate = False
