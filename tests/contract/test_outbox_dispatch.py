"""Dispatcher and reconciler offline: SQLite, an in-memory engine and injected crashes."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine
from temporalio.client import Client
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.service import RPCError, RPCStatusCode

from careevidence.adapters.config import Settings
from careevidence.adapters.db import UnsafeDatabaseRoleError, build_engine, metadata
from careevidence.adapters.documents import SqlDocumentRepository
from careevidence.adapters.ingestion_runs import SqlIngestionRunStore, open_ingestion_run_store
from careevidence.adapters.temporal import TemporalWorkflowStarter
from careevidence.application.dispatch import (
    PAGE_SIZE,
    DispatchOutboxUseCase,
    DispatchReport,
    ReconcileReport,
    ReconcileRunsUseCase,
)
from careevidence.domain.errors import UpstreamUnavailableError
from careevidence.domain.ingestion_runs import IngestionRequest, IngestionRunStatus, WorkflowState
from careevidence.telemetry.logging import configure_logging
from careevidence.workers import dispatcher
from tests.contract.document_repository_contract import (
    FixedClock,
    make_version,
    new_scope,
    seed_tenants,
)
from tests.contract.ingestion_run_contract import (
    IngestionRunStoreContract,
    add_document,
    all_pending,
    is_pending,
    pending_request,
    repeat_event,
    run_of,
)
from tests.contract.workflow_starter_contract import Close, WorkflowStarterContract, new_request

pytestmark = pytest.mark.contract


class CrashError(Exception):
    """Stands for a process that dies at this point."""


class MemoryStarter:
    """Follows the Temporal rules: an ID opens once, and a closed one is refused silently."""

    def __init__(self) -> None:
        self.workflows: dict[str, WorkflowState] = {}
        self.opened: list[str] = []
        self.available = True

    async def start(self, request: IngestionRequest) -> None:
        self._require_available()
        if request.run_id not in self.workflows:
            self.opened.append(request.run_id)
            self.workflows[request.run_id] = WorkflowState.OPEN

    async def state(self, run_id: str) -> WorkflowState:
        self._require_available()
        return self.workflows.get(run_id, WorkflowState.MISSING)

    def _require_available(self) -> None:
        if not self.available:
            raise UpstreamUnavailableError


class CrashingStore(SqlIngestionRunStore):
    """Dies after the workflow started and before the event is marked."""

    def mark_accepted(self, request: IngestionRequest) -> None:
        raise CrashError


class CrashingStarter(MemoryStarter):
    """Dies after the run exists and before the workflow starts."""

    async def start(self, request: IngestionRequest) -> None:
        raise CrashError


@pytest.fixture
def raw(tmp_path: Path) -> Iterator[Engine]:
    engine = build_engine(f"sqlite+pysqlite:///{tmp_path / 'runs.sqlite3'}")
    metadata.create_all(engine)
    seed_tenants(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def documents(raw: Engine) -> SqlDocumentRepository:
    return SqlDocumentRepository(raw, FixedClock())


@pytest.fixture
def store(raw: Engine) -> SqlIngestionRunStore:
    return open_ingestion_run_store(raw.url.render_as_string(hide_password=False), FixedClock())


class TestSqliteStore(IngestionRunStoreContract):
    """The shared store contract on SQLite."""


class TestMemoryStarter(WorkflowStarterContract):
    """The fake used below follows the same contract as the real server."""

    @pytest.fixture
    def starter(self) -> MemoryStarter:
        return MemoryStarter()

    @pytest.fixture
    def close(self, starter: MemoryStarter) -> Close:
        async def close(run_id: str) -> None:
            starter.workflows[run_id] = WorkflowState.FAILED

        return close


def dispatch(store: SqlIngestionRunStore, starter: MemoryStarter) -> DispatchReport:
    return asyncio.run(DispatchOutboxUseCase(store, starter).execute())


def reconcile(store: SqlIngestionRunStore, starter: MemoryStarter) -> ReconcileReport:
    return asyncio.run(ReconcileRunsUseCase(store, starter).execute())


def test_each_event_opens_one_workflow_across_pages(
    store: SqlIngestionRunStore, documents: SqlDocumentRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("careevidence.application.dispatch.PAGE_SIZE", 2)
    assert PAGE_SIZE > 2
    for _ in range(5):
        add_document(documents)
    starter = MemoryStarter()
    assert dispatch(store, starter) == DispatchReport(accepted=5)
    assert len(set(starter.opened)) == len(starter.opened) == 5
    assert dispatch(store, starter) == DispatchReport()


def test_a_crash_before_the_start_still_ends_in_one_workflow(
    store: SqlIngestionRunStore, documents: SqlDocumentRepository
) -> None:
    request = pending_request(store, add_document(documents))
    with pytest.raises(CrashError):
        dispatch(store, CrashingStarter())
    assert is_pending(store, request.event_id)
    starter = MemoryStarter()
    dispatch(store, starter)
    assert starter.opened == [request.run_id]


@pytest.mark.parametrize("closed_meanwhile", [False, True])
def test_a_crash_after_the_start_still_ends_in_one_workflow(
    store: SqlIngestionRunStore,
    documents: SqlDocumentRepository,
    raw: Engine,
    closed_meanwhile: bool,
) -> None:
    request = pending_request(store, add_document(documents))
    starter = MemoryStarter()
    with pytest.raises(CrashError):
        dispatch(CrashingStore(raw, FixedClock()), starter)
    assert is_pending(store, request.event_id)
    if closed_meanwhile:
        starter.workflows[request.run_id] = WorkflowState.COMPLETED
    dispatch(store, starter)
    assert starter.opened == [request.run_id]
    assert not is_pending(store, request.event_id)


def test_a_finished_run_is_not_opened_again_after_the_engine_forgets_it(
    store: SqlIngestionRunStore, documents: SqlDocumentRepository
) -> None:
    request = pending_request(store, add_document(documents))
    store.claim(request)
    store.finish(request.run_id, IngestionRunStatus.SUCCEEDED)
    starter = MemoryStarter()
    dispatch(store, starter)
    assert starter.opened == []
    assert not is_pending(store, request.event_id)


def test_an_outage_leaves_every_event_pending(
    store: SqlIngestionRunStore, documents: SqlDocumentRepository
) -> None:
    for _ in range(3):
        add_document(documents)
    starter = MemoryStarter()
    starter.available = False
    with pytest.raises(UpstreamUnavailableError):
        dispatch(store, starter)
    assert len(all_pending(store)) == 3
    starter.available = True
    assert dispatch(store, starter).accepted == 3


def test_a_rolled_back_change_starts_nothing(
    store: SqlIngestionRunStore, documents: SqlDocumentRepository
) -> None:
    class BrokenClock(FixedClock):
        calls = 0

        def now_utc(self) -> Any:
            # The first call dates the rows, and the second one dates the event.
            self.calls += 1
            if self.calls == 2:
                raise CrashError
            return super().now_utc()

    scope = new_scope()
    broken = SqlDocumentRepository(documents._engine, BrokenClock())
    with pytest.raises(CrashError):
        broken.add_version(scope, make_version(scope))
    starter = MemoryStarter()
    assert dispatch(store, starter) == DispatchReport()
    assert starter.opened == []


def test_a_second_request_waits_for_the_active_run(
    store: SqlIngestionRunStore, documents: SqlDocumentRepository, raw: Engine
) -> None:
    first = pending_request(store, add_document(documents))
    starter = MemoryStarter()
    dispatch(store, starter)
    event_id = repeat_event(raw, first)
    assert dispatch(store, starter) == DispatchReport(waiting=1)
    assert is_pending(store, event_id)
    starter.workflows[first.run_id] = WorkflowState.COMPLETED
    reconcile(store, starter)
    assert dispatch(store, starter) == DispatchReport(accepted=1)
    assert len(starter.opened) == 2


def test_waiting_events_are_seen_once_in_each_pass(
    store: SqlIngestionRunStore,
    documents: SqlDocumentRepository,
    raw: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("careevidence.application.dispatch.PAGE_SIZE", 2)
    requests = [pending_request(store, add_document(documents)) for _ in range(3)]
    starter = MemoryStarter()
    dispatch(store, starter)
    for request in requests:
        repeat_event(raw, request)
    assert dispatch(store, starter) == DispatchReport(waiting=3)


def test_the_reconciler_restarts_a_lost_workflow_and_leaves_an_open_one(
    store: SqlIngestionRunStore, documents: SqlDocumentRepository, raw: Engine
) -> None:
    lost, kept = (pending_request(store, add_document(documents)) for _ in range(2))
    starter = MemoryStarter()
    dispatch(store, starter)
    del starter.workflows[lost.run_id]
    assert reconcile(store, starter) == ReconcileReport(restarted=1)
    assert starter.opened.count(lost.run_id) == 2
    assert starter.opened.count(kept.run_id) == 1
    assert run_of(raw, kept.run_id)["status"] == IngestionRunStatus.RUNNING


@pytest.mark.parametrize(
    ("state", "status"),
    [
        (WorkflowState.COMPLETED, IngestionRunStatus.SUCCEEDED),
        (WorkflowState.FAILED, IngestionRunStatus.FAILED),
        (WorkflowState.CANCELED, IngestionRunStatus.CANCELED),
    ],
)
def test_the_reconciler_records_how_a_closed_workflow_ended(
    store: SqlIngestionRunStore,
    documents: SqlDocumentRepository,
    raw: Engine,
    state: WorkflowState,
    status: IngestionRunStatus,
) -> None:
    request = pending_request(store, add_document(documents))
    starter = MemoryStarter()
    dispatch(store, starter)
    starter.workflows[request.run_id] = state
    assert reconcile(store, starter) == ReconcileReport(finished=1)
    assert run_of(raw, request.run_id)["status"] == status
    assert reconcile(store, starter) == ReconcileReport()


def test_the_run_id_is_stable_and_names_nobody() -> None:
    request = new_request()
    assert len(request.run_id) <= 64
    for name in ("tenant_id", "patient_id", "document_id", "event_id"):
        assert getattr(request, name) not in request.run_id


class StubClient:
    """Records the call and answers with a prepared error."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.options: dict[str, Any] = {}

    async def start_workflow(self, _name: str, _argument: object, **options: Any) -> None:
        self.options = options
        if self.error:
            raise self.error

    def get_workflow_handle(self, _run_id: str) -> StubClient:
        return self

    async def describe(self, **_options: object) -> None:
        assert self.error
        raise self.error


def temporal(client: Any) -> TemporalWorkflowStarter:
    return TemporalWorkflowStarter(client, "queue")


def test_temporal_gets_nothing_readable_besides_the_opaque_id() -> None:
    client, request = StubClient(), new_request()
    asyncio.run(temporal(client).start(request))
    assert client.options["id"] == request.run_id
    readable = {"memo", "search_attributes", "static_summary", "static_details"}
    assert not readable & client.options.keys()


def test_temporal_errors_become_domain_errors_without_details() -> None:
    request = new_request()
    closed = WorkflowAlreadyStartedError(request.run_id, "DocumentIngestionWorkflow")
    asyncio.run(temporal(StubClient(closed)).start(request))

    down = StubClient(RPCError("secret detail", RPCStatusCode.UNAVAILABLE, b""))
    for call in (temporal(down).start(request), temporal(down).state(request.run_id)):
        with pytest.raises(UpstreamUnavailableError) as caught:
            asyncio.run(call)
        assert "secret" not in str(caught.value)

    gone = StubClient(RPCError("not found", RPCStatusCode.NOT_FOUND, b""))
    assert asyncio.run(temporal(gone).state(request.run_id)) is WorkflowState.MISSING


def test_the_process_survives_an_outage_and_goes_on(
    store: SqlIngestionRunStore,
    documents: SqlDocumentRepository,
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging()
    request = pending_request(store, add_document(documents))
    starter = MemoryStarter()
    starter.available = False

    async def scenario() -> None:
        stop = asyncio.Event()
        running = asyncio.create_task(
            dispatcher.run_until_stopped(
                DispatchOutboxUseCase(store, starter),
                ReconcileRunsUseCase(store, starter),
                stop,
                dispatch_seconds=0.01,
                reconcile_seconds=0.01,
            )
        )
        await asyncio.sleep(0.1)
        assert starter.opened == []
        starter.available = True
        while request.run_id not in starter.opened:
            await asyncio.sleep(0.01)
        starter.workflows[request.run_id] = WorkflowState.COMPLETED
        while store.claim(request) is not IngestionRunStatus.SUCCEEDED:
            await asyncio.sleep(0.01)
        stop.set()
        await running

    asyncio.run(asyncio.wait_for(scenario(), 20))
    events = [json.loads(line)["event"] for line in capsys.readouterr().out.splitlines()]
    assert events[0] == "outbox_dispatch_interrupted"
    assert {"outbox_dispatched", "ingestion_runs_reconciled"} <= set(events)


@pytest.mark.parametrize("failure", ["temporal", "database"])
def test_the_process_does_not_start_without_its_services(
    failure: str, raw: Engine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def refuse(*_args: object, **_kwargs: object) -> Client:
        raise RuntimeError("Failed client connect")

    def unsafe(*_args: object) -> None:
        raise UnsafeDatabaseRoleError

    monkeypatch.setattr(Client, "connect", refuse)
    monkeypatch.setattr(dispatcher, "stop_on_signals", lambda _stop: None)
    if failure == "database":
        monkeypatch.setattr(dispatcher, "open_ingestion_run_store", unsafe)
    configure_logging()
    settings = Settings(database_url=raw.url.render_as_string(hide_password=False))
    assert asyncio.run(dispatcher.run_dispatcher(settings)) == 1
    assert json.loads(capsys.readouterr().out)["event"] == "dispatcher_cannot_start"
