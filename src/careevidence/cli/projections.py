"""Bring the chosen projection up to date, once."""

from __future__ import annotations

from typing import Any

from careevidence.adapters.config import Settings
from careevidence.adapters.documents import SqlDocumentRepository, open_document_engine
from careevidence.adapters.memory import SystemClock
from careevidence.adapters.projections.backends import open_projection_store
from careevidence.adapters.projections.events import SqlProjectionEventSource
from careevidence.application.projections import ProjectDocumentsUseCase, ReconcileProjectionUseCase
from careevidence.domain.errors import ValidationError


def project_stored_documents(settings: Settings, *, reconcile: bool) -> dict[str, Any]:
    """Apply the pending events and return a summary with counts and times only.

    Two logins do it, and none can do both: one reads the events, which hold no patient text, and
    the other reads and writes one patient at a time.
    """
    if settings.outbox_database_url is None:
        raise ValidationError("CAREEVIDENCE_OUTBOX_DATABASE_URL is mandatory for this command.")
    clock = SystemClock()
    application = open_document_engine(settings.database_url)
    try:
        dispatcher = open_document_engine(settings.outbox_database_url)
        try:
            events = SqlProjectionEventSource(dispatcher, clock)
            documents = SqlDocumentRepository(application, clock)
            with open_projection_store(settings, application) as store:
                consumer = ProjectDocumentsUseCase(events, documents, store)
                report = consumer.execute()
                summary: dict[str, Any] = {
                    "backend": store.name,
                    "applied": report.applied,
                    "current": report.current,
                    "unreadable": report.unreadable,
                    "failed": report.failed,
                }
                if reconcile:
                    compared = ReconcileProjectionUseCase(events, documents, store).execute()
                    summary |= {
                        "checked": compared.checked,
                        "repaired": compared.repaired,
                        "failed_checks": compared.failed,
                    }
                lag = consumer.lag()
        finally:
            dispatcher.dispose()
    finally:
        application.dispose()
    oldest = lag.oldest_pending_at
    return summary | {
        "pending_events": lag.pending_events,
        "lag_seconds": (clock.now_utc() - oldest).total_seconds() if oldest else 0.0,
    }
