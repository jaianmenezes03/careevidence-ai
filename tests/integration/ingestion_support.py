"""Send documents through the outbox to the real workflow, and read what it left behind."""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import SecretStr
from sqlalchemy import select
from temporalio.client import Client, WorkflowHandle

from careevidence.adapters.config import Settings
from careevidence.adapters.db import (
    document_block_table,
    document_chunk_table,
    document_version_table,
    ingestion_run_table,
)
from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.adapters.ingestion_runs import SqlIngestionRunStore
from careevidence.adapters.memory import SystemClock
from careevidence.adapters.objects import S3ObjectStore, open_s3_object_store
from careevidence.adapters.parsing import RecordedParser
from careevidence.adapters.temporal import TemporalWorkflowStarter
from careevidence.application.dispatch import DispatchOutboxUseCase, ReconcileRunsUseCase
from careevidence.application.ingestion import IngestDocumentUseCase
from careevidence.domain.documents import DocumentVersion
from careevidence.domain.ingestion_runs import IngestionRequest
from careevidence.ingestion.chunking import split_document
from careevidence.ingestion.fixture_documents import fixture_intake
from careevidence.workers.temporal import connect
from careevidence.workflows.document_ingestion import DocumentIngestionWorkflow, IngestionOutcome
from tests.contract.document_repository_contract import events_of, new_scope
from tests.contract.ingestion_run_contract import pending_request
from tests.integration.conftest import PostgresDatabase
from tests.integration.processes import WAIT_SECONDS, WorkerProcess, until
from tests.integration.test_object_store import ACCESS_KEY, SECRET_KEY

H2 = Path("data/fixtures/h2")
DOCUMENT = (H2 / "documents/tenant_alpha/patient_syn_02/labdoc_syn_02.v1.r1.pdf").read_bytes()
HOSTILE = (H2 / "hostile/active_script.pdf").read_bytes()

type Handle = WorkflowHandle[DocumentIngestionWorkflow, IngestionOutcome]


@dataclass(frozen=True)
class Platform:
    """One database, the shared object store and a workflow queue of its own."""

    postgres: PostgresDatabase
    queue: str
    folder: Path

    @property
    def objects(self) -> S3ObjectStore:
        return open_s3_object_store(
            Settings(
                object_store_access_key=ACCESS_KEY, object_store_secret_key=SecretStr(SECRET_KEY)
            )
        )

    @contextmanager
    def workflow_worker(self) -> Iterator[WorkerProcess]:
        with WorkerProcess(
            "careevidence.workers.temporal",
            self.folder / f"workflows-{uuid4().hex}.log",
            CAREEVIDENCE_TEMPORAL_TASK_QUEUE=self.queue,
        ) as worker:
            yield worker

    def document_worker(self, module: str, *arguments: str, **more: str) -> WorkerProcess:
        environment = {
            "CAREEVIDENCE_DATABASE_URL": self.postgres.app.url.render_as_string(
                hide_password=False
            ),
            "CAREEVIDENCE_OBJECT_STORE_ACCESS_KEY": ACCESS_KEY,
            "CAREEVIDENCE_OBJECT_STORE_SECRET_KEY": SECRET_KEY,
            **more,
        }
        log = self.folder / f"documents-{uuid4().hex}.log"
        return WorkerProcess(module, log, *arguments, **environment)

    def receive(self, content: bytes) -> IngestionRequest:
        """Store a new document of a new patient and return the request of its event."""
        scope = new_scope()
        version = DocumentVersion(
            tenant_id=scope.tenant_id,
            patient_id=scope.patient_id,
            document_id=f"doc_{uuid4().hex}",
            version_id="v1",
            content_sha256=hashlib.sha256(content).hexdigest(),
            media_type="application/pdf",
            size_bytes=len(content),
            recorded_at=datetime(2026, 5, 2, tzinfo=UTC),
        )
        IngestDocumentUseCase(
            SqlDocumentRepository(self.postgres.app, SystemClock()),
            self.objects,
            fixture_intake(),
            RecordedParser({}),
            split_document,
        ).receive(scope, version, content)
        return pending_request(self.runs, version.document_id)

    @property
    def runs(self) -> SqlIngestionRunStore:
        return SqlIngestionRunStore(self.postgres.dispatcher, SystemClock())

    async def dispatch(self, client: Client, request: IngestionRequest) -> Handle:
        """Start the workflow the way the dispatcher does."""
        await DispatchOutboxUseCase(self.runs, self._starter(client)).execute()
        return client.get_workflow_handle_for(DocumentIngestionWorkflow.run, request.run_id)

    async def reconcile(self, client: Client) -> None:
        await ReconcileRunsUseCase(self.runs, self._starter(client)).execute()

    def _starter(self, client: Client) -> TemporalWorkflowStarter:
        return TemporalWorkflowStarter(client, self.queue)

    def effects(self, request: IngestionRequest) -> dict[str, Any]:
        """Everything stored about one document, without the IDs that differ between documents."""
        version, block, chunk = document_version_table, document_block_table, document_chunk_table
        run, document_id = ingestion_run_table, request.document_id

        def rows(table: Any, *columns: Any) -> list[tuple[Any, ...]]:
            query = select(*columns).where(table.c.document_id == document_id)
            with self.postgres.admin.connect() as connection:
                return sorted(map(tuple, connection.execute(query)), key=repr)

        keys = self.objects.list_keys(request.tenant_id)
        return {
            "version": rows(version, version.c.state, version.c.failure_reason),
            "blocks": rows(block, block.c.block_id, block.c.text),
            "chunks": rows(chunk, chunk.c.text),
            "events": [e["event_type"] for e in events_of(self.postgres.admin, document_id)],
            "objects": sum(document_id in key for key in keys),
            "runs": rows(run, run.c.status),
        }


async def open_client() -> Client:
    return await connect(Settings(), role="test")


async def result_of(handle: Handle) -> IngestionOutcome:
    return await asyncio.wait_for(handle.result(), WAIT_SECONDS)


async def wait_for(condition: Any, what: str) -> None:
    async def check() -> bool:
        return bool(condition())

    await until(check, what)
