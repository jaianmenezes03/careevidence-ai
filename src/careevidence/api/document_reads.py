"""Wire the evidence and document reads to PostgreSQL and the object store."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock

from careevidence.adapters.audit import SqlAuditLog
from careevidence.adapters.config import Settings
from careevidence.adapters.db import UnsafeDatabaseRoleError
from careevidence.adapters.documents import SqlDocumentRepository, open_document_engine
from careevidence.adapters.memory import SystemClock
from careevidence.adapters.objects import open_s3_object_store
from careevidence.application.audit import AuditedReader
from careevidence.application.evidence import ReadDocumentUseCase, ReadEvidenceUseCase
from careevidence.domain.errors import CareEvidenceError, UpstreamUnavailableError
from careevidence.telemetry.logging import get_logger

_log = get_logger("careevidence.api")


@dataclass(frozen=True, slots=True)
class DocumentReads:
    """The two reads of the evidence viewer."""

    evidence: ReadEvidenceUseCase
    document: ReadDocumentUseCase


type OpenDocumentReads = Callable[[], DocumentReads]


def open_document_reads(settings: Settings) -> DocumentReads:
    """Connect with the application login, refused when it could bypass row-level security."""
    clock = SystemClock()
    objects = open_s3_object_store(settings)
    engine = open_document_engine(settings.database_url)
    repository = SqlDocumentRepository(engine, clock)
    reader = AuditedReader(SqlAuditLog(engine), clock)
    return DocumentReads(
        ReadEvidenceUseCase(repository, reader), ReadDocumentUseCase(repository, objects, reader)
    )


def lazy_document_reads(settings: Settings) -> OpenDocumentReads:
    """Connect on the first use, so the other routes work without a database.

    A failed attempt is not kept: the next request tries again.
    """
    lock = Lock()
    opened: list[DocumentReads] = []

    def get() -> DocumentReads:
        with lock:
            if not opened:
                try:
                    opened.append(open_document_reads(settings))
                except (CareEvidenceError, UnsafeDatabaseRoleError) as error:
                    _log.error("document_reads_unavailable", error=type(error).__name__)
                    raise UpstreamUnavailableError from None
            return opened[0]

    return get
