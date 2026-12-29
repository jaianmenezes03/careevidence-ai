"""Outbox dispatch on the real Temporal server. An unreachable server is a failure, never a skip.

Run it with ``uv run poe temporal-up`` and ``uv run poe test-temporal``. No worker runs here, so
each workflow stays open until the test closes it. The events live in SQLite; the same store is
tested on PostgreSQL in ``test_postgres_ingestion_runs.py``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine
from temporalio.client import Client, WorkflowExecutionDescription

from careevidence.adapters.config import Settings
from careevidence.adapters.db import build_engine, metadata
from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.adapters.ingestion_runs import SqlIngestionRunStore
from careevidence.adapters.temporal import TemporalWorkflowStarter
from careevidence.application.dispatch import DispatchOutboxUseCase, ReconcileRunsUseCase
from careevidence.domain.ingestion_runs import IngestionRequest, IngestionRunStatus, WorkflowState
from careevidence.workers.temporal import connect
from tests.contract.document_repository_contract import FixedClock, seed_tenants
from tests.contract.ingestion_run_contract import (
    add_document,
    is_pending,
    pending_request,
    run_of,
)
from tests.contract.workflow_starter_contract import Close, WorkflowStarterContract

pytestmark = pytest.mark.integration

# Nobody polls this queue.
QUEUE = "outbox-dispatch-test"


async def _client() -> Client:
    return await connect(Settings(), role="test")


async def _close(run_id: str) -> None:
    await (await _client()).get_workflow_handle(run_id).terminate(reason="end of test")


class ConnectingStarter:
    """Connect inside each call, because every test step runs in its own event loop."""

    async def start(self, request: IngestionRequest) -> None:
        await TemporalWorkflowStarter(await _client(), QUEUE).start(request)

    async def state(self, run_id: str) -> WorkflowState:
        return await TemporalWorkflowStarter(await _client(), QUEUE).state(run_id)


class TestTemporalStarter(WorkflowStarterContract):
    @pytest.fixture
    def starter(self) -> ConnectingStarter:
        return ConnectingStarter()

    @pytest.fixture
    def close(self) -> Close:
        return _close


@pytest.fixture
def raw(tmp_path: Path) -> Iterator[Engine]:
    engine = build_engine(f"sqlite+pysqlite:///{tmp_path / 'dispatch.sqlite3'}")
    metadata.create_all(engine)
    seed_tenants(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def store(raw: Engine) -> SqlIngestionRunStore:
    return SqlIngestionRunStore(raw, FixedClock())


@pytest.fixture
def request_to_run(raw: Engine, store: SqlIngestionRunStore) -> IngestionRequest:
    return pending_request(store, add_document(SqlDocumentRepository(raw, FixedClock())))


class LosingStore(SqlIngestionRunStore):
    """The process dies after Temporal accepted the workflow and before the event is marked."""

    def mark_accepted(self, request: IngestionRequest) -> None:
        raise ConnectionAbortedError


async def _describe(run_id: str) -> WorkflowExecutionDescription:
    return await (await _client()).get_workflow_handle(run_id).describe()


def test_a_crash_and_two_dispatchers_leave_one_workflow(
    raw: Engine, store: SqlIngestionRunStore, request_to_run: IngestionRequest
) -> None:
    async def scenario() -> None:
        run_id, starter = request_to_run.run_id, ConnectingStarter()
        with pytest.raises(ConnectionAbortedError):
            await DispatchOutboxUseCase(LosingStore(raw, FixedClock()), starter).execute()
        first = await _describe(run_id)
        assert is_pending(store, request_to_run.event_id)

        await asyncio.gather(*(DispatchOutboxUseCase(store, starter).execute() for _ in range(2)))
        assert (await _describe(run_id)).run_id == first.run_id
        assert not is_pending(store, request_to_run.event_id)

        await _close(run_id)
        await starter.start(request_to_run)
        assert (await _describe(run_id)).run_id == first.run_id

        await ReconcileRunsUseCase(store, starter).execute()
        assert run_of(raw, run_id)["status"] == IngestionRunStatus.FAILED

    asyncio.run(scenario())


def test_what_temporal_lists_about_a_run_names_no_patient(
    store: SqlIngestionRunStore, request_to_run: IngestionRequest
) -> None:
    async def scenario() -> None:
        await DispatchOutboxUseCase(store, ConnectingStarter()).execute()
        try:
            description = await _describe(request_to_run.run_id)
        finally:
            await _close(request_to_run.run_id)
        assert await description.memo() == {}
        assert len(description.typed_search_attributes) == 0
        listed = str(description.raw_description)
        assert request_to_run.run_id in listed
        for private in ("patient_id", "document_id", "tenant_id"):
            assert getattr(request_to_run, private) not in listed

    asyncio.run(scenario())
