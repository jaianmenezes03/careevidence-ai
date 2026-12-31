"""Document ingestion on real Temporal, PostgreSQL and Garage. A missing one is a failure.

Run it with ``uv run poe temporal-up``, ``postgres-up``, ``objects-up`` and ``test-ingestion``.
Only the parser is scripted; ``test_ingestion_container.py`` uses the real one. The document queue
has a fixed name, so no other document worker may run, and these tests never run in parallel.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from temporalio.api.enums.v1 import EventType
from temporalio.client import WorkflowFailureError
from temporalio.exceptions import ActivityError, ApplicationError, CancelledError
from temporalio.worker import Replayer

from careevidence.domain.documents import DocumentState
from careevidence.domain.errors import QuarantineReason
from careevidence.domain.ingestion_runs import IngestionRequest
from careevidence.workflows.document_ingestion import DocumentIngestionWorkflow, IngestionOutcome
from tests.contract.workflow_history import document_lines, leaks, patient_names
from tests.integration.conftest import PostgresDatabase
from tests.integration.ingestion_support import (
    DOCUMENT,
    HOSTILE,
    Handle,
    Platform,
    open_client,
    result_of,
    wait_for,
)
from tests.integration.processes import WorkerProcess, restart_temporal, until
from tests.integration.test_object_store import SECRET_KEY

pytestmark = pytest.mark.integration

WORKER = "tests.integration.scripted_document_worker"
DONE = IngestionOutcome(DocumentState.UNEMBEDDED)
EVENTS = [
    "document.version_added",
    "document.parsed",
    "document.chunked",
    "document.state_changed",
]


class Scripted(Platform):
    @property
    def parser_log(self) -> list[str]:
        path = self.folder / "parser.log"
        return path.read_text("utf-8").split() if path.exists() else []

    def hold(self) -> None:
        (self.folder / "hold").touch()

    def release(self) -> None:
        (self.folder / "hold").unlink()

    def worker(self) -> WorkerProcess:
        return self.document_worker(WORKER, str(self.folder))


@pytest.fixture
def platform(postgres: PostgresDatabase, tmp_path: Path) -> Iterator[Scripted]:
    scripted = Scripted(postgres, f"ingestion-{uuid4().hex}", tmp_path)
    with scripted.workflow_worker():
        yield scripted


async def _completed_steps(handle: Handle) -> int:
    history = await handle.fetch_history()
    completed = EventType.EVENT_TYPE_ACTIVITY_TASK_COMPLETED
    return sum(event.event_type == completed for event in history.events)


async def _cancellation_reached_the_step(handle: Handle) -> bool:
    history = await handle.fetch_history()
    requested = EventType.EVENT_TYPE_ACTIVITY_TASK_CANCEL_REQUESTED
    return any(event.event_type == requested for event in history.events)


async def _attempts(handle: Handle) -> list[int]:
    history = await handle.fetch_history()
    return [
        event.activity_task_started_event_attributes.attempt
        for event in history.events
        if event.event_type == EventType.EVENT_TYPE_ACTIVITY_TASK_STARTED
    ]


def _undisturbed(effects: dict[str, Any]) -> None:
    """What one calm run leaves: each effect exactly once."""
    assert effects["version"] == [("UNEMBEDDED", None)]
    assert effects["events"] == EVENTS
    assert effects["objects"] == 1
    assert effects["runs"] == [("SUCCEEDED",)]
    assert effects["blocks"] and effects["chunks"]


async def _calm_effects(platform: Scripted) -> dict[str, Any]:
    client = await open_client()
    request = platform.receive(DOCUMENT)
    with platform.worker():
        assert await result_of(await platform.dispatch(client, request)) == DONE
    await platform.reconcile(client)
    effects = platform.effects(request)
    _undisturbed(effects)
    (platform.folder / "parser.log").unlink()
    return effects


def test_a_document_is_ingested_and_its_history_reveals_nothing(platform: Scripted) -> None:
    async def scenario() -> None:
        client = await open_client()
        request = platform.receive(DOCUMENT)
        with platform.worker():
            handle = await platform.dispatch(client, request)
            assert await result_of(handle) == DONE
        await platform.reconcile(client)
        _undisturbed(platform.effects(request))

        history = await handle.fetch_history()
        password = platform.postgres.app.url.password
        assert isinstance(password, str)
        private = document_lines(DOCUMENT) | patient_names() | {password, SECRET_KEY}
        assert len(document_lines(DOCUMENT)) > 3
        assert leaks(history.to_json(), private) == set()
        await Replayer(workflows=[DocumentIngestionWorkflow]).replay_workflow(history)

    asyncio.run(scenario())


def test_a_worker_killed_while_parsing_is_replaced(platform: Scripted) -> None:
    async def scenario() -> None:
        calm = await _calm_effects(platform)
        client = await open_client()
        request = platform.receive(DOCUMENT)
        platform.hold()
        with platform.worker() as first:
            handle = await platform.dispatch(client, request)
            await wait_for(lambda: platform.parser_log == ["started"], "the parser starts")
            first.kill()
        platform.release()
        with platform.worker():
            assert await result_of(handle) == DONE
        await platform.reconcile(client)
        assert platform.effects(request) == calm
        assert platform.parser_log == ["started", "started"]
        assert await _attempts(handle) == [2, 1]

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("write", "attempts"),
    [("save_parsed", [2, 1]), ("save_chunks", [1, 2]), ("set_state", [1, 2])],
)
def test_a_worker_that_dies_after_a_write_does_not_repeat_it(
    platform: Scripted, write: str, attempts: list[int]
) -> None:
    async def scenario() -> None:
        calm = await _calm_effects(platform)
        client = await open_client()
        request = platform.receive(DOCUMENT)
        (platform.folder / "crash_after").write_text(write, encoding="utf-8")
        with platform.worker() as first:
            handle = await platform.dispatch(client, request)
            await wait_for(lambda: not first.is_running, "the worker dies")
        with platform.worker():
            assert await result_of(handle) == DONE
        await platform.reconcile(client)
        assert platform.effects(request) == calm
        assert platform.parser_log == ["started"]
        assert await _attempts(handle) == attempts

    asyncio.run(scenario())


def test_a_hostile_file_goes_to_quarantine_without_retries(platform: Scripted) -> None:
    async def scenario() -> None:
        client = await open_client()
        request = platform.receive(HOSTILE)
        with platform.worker():
            handle = await platform.dispatch(client, request)
            assert await result_of(handle) == IngestionOutcome(
                DocumentState.FAILED, QuarantineReason.SCRIPT
            )
        await platform.reconcile(client)
        effects = platform.effects(request)
        assert effects["version"] == [("FAILED", "script")]
        assert effects["events"] == ["document.version_added", "document.state_changed"]
        assert effects["runs"] == [("SUCCEEDED",)]
        assert await _attempts(handle) == [1]
        assert platform.parser_log == []

    asyncio.run(scenario())


def test_a_cancelled_run_stops_the_parser_and_keeps_its_records(platform: Scripted) -> None:
    async def scenario() -> None:
        client = await open_client()
        request = platform.receive(DOCUMENT)
        platform.hold()
        with platform.worker():
            handle = await platform.dispatch(client, request)
            await wait_for(lambda: platform.parser_log == ["started"], "the parser starts")
            await handle.cancel()
            with pytest.raises(WorkflowFailureError) as caught:
                await result_of(handle)
            # The run ended only after the parser did.
            assert platform.parser_log == ["started", "stopped"]
        assert isinstance(caught.value.cause, CancelledError)
        await platform.reconcile(client)
        effects = platform.effects(request)
        assert effects["version"] == [("INCOMPLETE", None)]
        assert effects["events"] == ["document.version_added"]
        assert effects["objects"] == 1
        assert effects["runs"] == [("CANCELED",)]

    asyncio.run(scenario())


def test_a_parser_that_finishes_before_the_cancellation_ends_the_run(platform: Scripted) -> None:
    """The worker learns of a cancellation with a heartbeat, up to 20 seconds later."""

    async def scenario() -> None:
        client = await open_client()
        request = platform.receive(DOCUMENT)
        platform.hold()
        with platform.worker():
            handle = await platform.dispatch(client, request)
            await wait_for(lambda: platform.parser_log == ["started"], "the parser starts")
            await handle.cancel()
            await until(
                lambda: _cancellation_reached_the_step(handle), "the workflow asks the step to stop"
            )
            platform.release()
            with pytest.raises(WorkflowFailureError) as caught:
                await result_of(handle)
        assert isinstance(caught.value.cause, CancelledError)
        assert platform.parser_log == ["started"]
        assert await _completed_steps(handle) == 1
        await platform.reconcile(client)
        effects = platform.effects(request)
        assert effects["version"] == [("INCOMPLETE", None)]
        assert effects["events"] == ["document.version_added", "document.parsed"]
        assert effects["blocks"] and not effects["chunks"]
        assert effects["runs"] == [("CANCELED",)]

    asyncio.run(scenario())


@pytest.mark.parametrize("field", ["tenant_id", "patient_id"])
def test_a_request_for_another_owner_is_refused_at_once(platform: Scripted, field: str) -> None:
    async def scenario() -> None:
        client = await open_client()
        request = platform.receive(DOCUMENT)
        other = {"tenant_id": "tenant_beta", "patient_id": f"patient_{uuid4().hex}"}
        forged: IngestionRequest = replace(
            request, event_id=f"evt_{uuid4().hex}", **{field: other[field]}
        )
        before = platform.effects(request)
        with platform.worker():
            handle: Handle = await client.start_workflow(
                DocumentIngestionWorkflow.run,
                forged,
                id=forged.run_id,
                task_queue=platform.queue,
            )
            with pytest.raises(WorkflowFailureError) as caught:
                await result_of(handle)
            failure = caught.value.cause
            assert isinstance(failure, ActivityError)
            assert isinstance(failure.cause, ApplicationError)
            assert failure.cause.type == "not_found"
            assert await _attempts(handle) == [1]
            assert platform.effects(request) == before
            assert platform.parser_log == []
            # The real event is still pending, and must not run during the next test.
            assert await result_of(await platform.dispatch(client, request)) == DONE

    asyncio.run(scenario())


def test_an_ingestion_survives_a_server_restart(platform: Scripted) -> None:
    async def scenario() -> None:
        calm = await _calm_effects(platform)
        client = await open_client()
        request = platform.receive(DOCUMENT)
        platform.hold()
        with platform.worker():
            handle = await platform.dispatch(client, request)
            await wait_for(lambda: platform.parser_log == ["started"], "the parser starts")
            restart_temporal()
            platform.release()
            assert await result_of(handle) == DONE
        await platform.reconcile(client)
        assert platform.effects(request) == calm
        assert await _completed_steps(handle) == 2

    asyncio.run(scenario())
