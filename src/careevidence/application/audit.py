"""Reads that leave an audit event. Without the event, the caller gets no data (ADR-033)."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from uuid import uuid4

from careevidence.domain.audit import AuditAction, AuditEvent, AuditOutcome
from careevidence.domain.entities import ActorContext
from careevidence.domain.errors import (
    CareEvidenceError,
    NotFoundError,
    UpstreamDataError,
    UpstreamUnavailableError,
)
from careevidence.domain.ports import AuditLogPort, ClockPort
from careevidence.telemetry.logging import get_correlation_id, get_logger

_log = get_logger("careevidence.audit")
_MAX_REFERENCE = 128


def audit_reference(*ids: str) -> str:
    """Name a resource by its IDs. When they do not fit in the audit, they are hashed."""
    reference = "/".join(ids)
    if len(reference) <= _MAX_REFERENCE:
        return reference
    return f"sha256:{hashlib.sha256(reference.encode()).hexdigest()}"


class AuditedReader:
    """Runs a read and records how it ended."""

    def __init__(self, audit: AuditLogPort, clock: ClockPort) -> None:
        self._audit = audit
        self._clock = clock

    def read[T](
        self,
        actor: ActorContext,
        action: AuditAction,
        resource: str,
        read: Callable[[], T],
        *,
        run_id: str | None = None,
    ) -> T:
        """Return the data only after the access is recorded.

        ``run_id`` must be a run that the caller may open, never plain text from a request.
        """
        try:
            data = read()
        except NotFoundError:
            self._record_refusal(actor, action, resource, AuditOutcome.DENIED, run_id)
            raise
        except UpstreamDataError:
            self._record_refusal(actor, action, resource, AuditOutcome.INVALID, run_id)
            raise
        try:
            self._record(actor, action, resource, AuditOutcome.ALLOWED, run_id)
        except CareEvidenceError as error:
            _log.error("audit_write_failed", action=action.value, error=error.code)
            raise UpstreamUnavailableError("The access could not be recorded.") from None
        return data

    def _record_refusal(
        self,
        actor: ActorContext,
        action: AuditAction,
        resource: str,
        outcome: AuditOutcome,
        run_id: str | None,
    ) -> None:
        """Record a refusal. If that fails the answer stays the same, and no data leaves."""
        try:
            self._record(actor, action, resource, outcome, run_id)
        except CareEvidenceError as error:
            _log.error("audit_write_failed", action=action.value, error=error.code)

    def _record(
        self,
        actor: ActorContext,
        action: AuditAction,
        resource: str,
        outcome: AuditOutcome,
        run_id: str | None,
    ) -> None:
        self._audit.record(
            AuditEvent(
                audit_id=f"aud_{uuid4().hex}",
                tenant_id=actor.tenant_id,
                actor_id=actor.actor_id,
                action=action,
                resource_ref=resource,
                outcome=outcome,
                correlation_id=get_correlation_id(),
                created_at=self._clock.now_utc(),
                run_id=run_id,
            )
        )
