"""A stored H2 document with its citations, and the API that serves them."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import Engine, select

from careevidence.adapters.audit import SqlAuditLog, SqlAuditTrail
from careevidence.adapters.citations import RegistryCitations
from careevidence.adapters.config import Settings
from careevidence.adapters.db import audit_event_table, build_engine, metadata
from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.adapters.fhir import build_fixture_reader
from careevidence.adapters.memory import SystemClock
from careevidence.adapters.objects import FilesystemObjectStore
from careevidence.adapters.parsing.recorded import RecordedParser
from careevidence.agents.graph.run_graph import ReadRunGraphUseCase
from careevidence.api.app import create_app
from careevidence.api.document_reads import DocumentReads, recorded_results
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
from careevidence.application.retrieval import ReadRecordedRetrievalUseCase
from careevidence.application.run_audit import ReadRunAuditUseCase
from careevidence.domain.documents import DocumentState, DocumentVersion
from careevidence.domain.evidence import EvidenceRef
from careevidence.domain.fhir import FhirScope
from careevidence.domain.ports import AuditLogPort
from careevidence.evidence.locator import cite_chunk
from careevidence.ingestion.chunking import split_document
from careevidence.ingestion.policies import load_policy_registry
from tests.contract.document_repository_contract import FixedClock, seed_tenants

PATIENT = "patient_syn_02"
QUOTE = "74.51"  # the glucose result, in row 1 and column 1
SCOPE = FhirScope("actor_1", "tenant_alpha", PATIENT)
DOCUMENTS = Path("data/fixtures/h2/documents/tenant_alpha/patient_syn_02")
CONTENT = (DOCUMENTS / "labdoc_syn_02.v1.r1.pdf").read_bytes()
RECORDS = build_fixture_reader(Path("data/fixtures/h1/fhir"))
POLICIES = load_policy_registry(Path("data/policies"))
PARSED = RecordedParser.from_directory(Path("tests/fixtures/parser")).parse(
    CONTENT, "application/pdf"
)


def headers(
    patients: str = PATIENT, tenant: str = "tenant_alpha", role: str = "reviewer"
) -> dict[str, str]:
    return {
        "X-Dev-Actor-Id": "actor_1",
        "X-Dev-Tenant-Id": tenant,
        "X-Dev-Roles": role,
        "X-Dev-Patients": patients,
        "X-Request-ID": "req_fixed",
    }


@dataclass(frozen=True)
class EvidenceApi:
    engine: Engine
    objects_root: Path
    repository: SqlDocumentRepository
    client: TestClient
    version: DocumentVersion
    citations: tuple[EvidenceRef, ...]

    @property
    def cell(self) -> EvidenceRef:
        return next(c for c in self.citations if c.locator.identity()[3] == QUOTE)

    @property
    def evidence_url(self) -> str:
        return f"/v1/evidence/{self.cell.evidence_id}"

    @property
    def content_url(self) -> str:
        return f"/v1/documents/{self.version.document_id}/versions/v1/content"

    def audit(self) -> list[tuple[str, str, str, str]]:
        table = audit_event_table
        query = select(table.c.tenant_id, table.c.action, table.c.resource_ref, table.c.outcome)
        with self.engine.connect() as connection:
            return [
                (row.tenant_id, row.action, row.resource_ref, row.outcome)
                for row in connection.execute(query)
            ]


def open_api(
    directory: Path, audit: AuditLogPort | None = None, settings: Settings | None = None
) -> EvidenceApi:
    settings = settings or Settings()
    engine = build_engine(f"sqlite+pysqlite:///{directory / 'documents.sqlite3'}")
    metadata.create_all(engine)
    seed_tenants(engine)
    root = directory / "objects"
    root.mkdir()
    objects, repository = FilesystemObjectStore(root), SqlDocumentRepository(engine, FixedClock())
    version, citations = store_document(repository, objects)
    reader = AuditedReader(audit or SqlAuditLog(engine), FixedClock())
    reads = DocumentReads(
        ListCaseEvidenceUseCase(repository, reader),
        ReadEvidenceUseCase(repository, RECORDS, RegistryCitations(POLICIES), reader),
        ReadDocumentUseCase(repository, objects, reader),
        ListDocumentVersionsUseCase(repository, reader, SystemClock()),
        CompareVersionsUseCase(repository, reader),
        ReadRunGraphUseCase(RECORDS, reader),
        ReadRecordedRetrievalUseCase(recorded_results(settings), reader),
        ReadRunAuditUseCase(SqlAuditTrail(engine), reader),
    )
    client = TestClient(create_app(settings, lambda: reads), raise_server_exceptions=False)
    return EvidenceApi(engine, root, repository, client, version, citations)


def store_document(
    repository: SqlDocumentRepository, objects: FilesystemObjectStore
) -> tuple[DocumentVersion, tuple[EvidenceRef, ...]]:
    version = DocumentVersion(
        tenant_id=SCOPE.tenant_id,
        patient_id=SCOPE.patient_id,
        document_id="labdoc_syn_02",
        version_id="v1",
        content_sha256=hashlib.sha256(CONTENT).hexdigest(),
        media_type="application/pdf",
        size_bytes=len(CONTENT),
        recorded_at=datetime(2026, 3, 1, tzinfo=UTC),
    )
    key = (SCOPE, version.document_id, version.version_id)
    parents = split_document(version, PARSED)
    objects.put(version, CONTENT)
    repository.add_version(SCOPE, version)
    repository.save_parsed(*key, PARSED)
    repository.save_chunks(*key, parents)
    repository.set_state(*key, DocumentState.UNEMBEDDED)
    children = [child for parent in parents for child in parent.children]
    citations = tuple(c for child in children for c in cite_chunk(version, PARSED, child))
    for citation in citations:
        repository.add_evidence(SCOPE, citation)
    return version, citations
