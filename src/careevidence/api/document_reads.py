"""Wire the evidence and document reads to PostgreSQL and the object store."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock

from careevidence.adapters.audit import SqlAuditLog, SqlAuditTrail
from careevidence.adapters.citations import HapiRecords, RegistryCitations
from careevidence.adapters.config import Settings
from careevidence.adapters.db import UnsafeDatabaseRoleError
from careevidence.adapters.documents import SqlDocumentRepository, open_document_engine
from careevidence.adapters.memory import SystemClock
from careevidence.adapters.objects import open_s3_object_store
from careevidence.agents.graph.run_graph import ReadRunGraphUseCase
from careevidence.application.audit import AuditedReader
from careevidence.application.document_versions import (
    CompareVersionsUseCase,
    ListDocumentVersionsUseCase,
)
from careevidence.application.evidence import (
    ListCaseEvidenceUseCase,
    ReadDocumentUseCase,
    ReadEvidenceUseCase,
)
from careevidence.application.retrieval import LoadResults, ReadRecordedRetrievalUseCase
from careevidence.application.run_audit import ReadRunAuditUseCase
from careevidence.domain.errors import CareEvidenceError, UpstreamUnavailableError
from careevidence.ingestion.policies import load_policy_registry
from careevidence.retrieval.recorded import load_recorded_results
from careevidence.telemetry.logging import get_logger

_log = get_logger("careevidence.api")


@dataclass(frozen=True, slots=True)
class DocumentReads:
    """The reads of the evidence viewer."""

    case_evidence: ListCaseEvidenceUseCase
    evidence: ReadEvidenceUseCase
    document: ReadDocumentUseCase
    versions: ListDocumentVersionsUseCase
    comparison: CompareVersionsUseCase
    run_graph: ReadRunGraphUseCase
    retrieval: ReadRecordedRetrievalUseCase
    run_audit: ReadRunAuditUseCase


type OpenDocumentReads = Callable[[], DocumentReads]


def recorded_results(settings: Settings) -> LoadResults:
    """Read the files on each call. They are few, and a failure is not kept."""
    return lambda: load_recorded_results(settings.retrieval_results, settings.retrieval_variants)


def open_document_reads(settings: Settings) -> DocumentReads:
    """Connect with the application login, refused when it could bypass row-level security."""
    clock = SystemClock()
    objects = open_s3_object_store(settings)
    policies = RegistryCitations(load_policy_registry(settings.policies))
    records = HapiRecords(settings.fhir_base_url)
    engine = open_document_engine(settings.database_url)
    repository = SqlDocumentRepository(engine, clock)
    reader = AuditedReader(SqlAuditLog(engine), clock)
    return DocumentReads(
        ListCaseEvidenceUseCase(repository, reader),
        ReadEvidenceUseCase(repository, records, policies, reader),
        ReadDocumentUseCase(repository, objects, reader),
        ListDocumentVersionsUseCase(repository, reader, clock),
        CompareVersionsUseCase(repository, reader),
        ReadRunGraphUseCase(records, reader),
        ReadRecordedRetrievalUseCase(recorded_results(settings), reader),
        ReadRunAuditUseCase(SqlAuditTrail(engine), reader),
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
