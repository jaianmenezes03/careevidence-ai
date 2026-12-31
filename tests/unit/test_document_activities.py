"""The ingestion activities with the real steps, inspection and store. The parser is a double."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from temporalio.exceptions import ApplicationError
from temporalio.testing import ActivityEnvironment

from careevidence.adapters.config import Settings
from careevidence.domain.documents import DocumentState, ParsedDocument
from careevidence.domain.errors import ProcessingStoppedError, UpstreamUnavailableError
from careevidence.domain.ingestion_runs import IngestionRequest
from careevidence.ingestion.fixture_documents import fixture_intake
from careevidence.workers import documents as worker
from careevidence.workers.activities import DocumentIngestionActivities, execution
from careevidence.workflows.document_ingestion import (
    CHUNK_TIMEOUT,
    HEARTBEAT_TIMEOUT,
    NOT_RETRIED,
    PARSE_TIMEOUT,
    RETRY,
    IngestionOutcome,
)
from tests.unit.test_ingestion_pipeline import DIGITAL, H2, SCOPE, Environment, version_of

pytestmark = pytest.mark.unit

INCOMPLETE = IngestionOutcome(DocumentState.INCOMPLETE)
UNEMBEDDED = IngestionOutcome(DocumentState.UNEMBEDDED)
STEPS = ("parse_document", "chunk_document")


class WaitingParser:
    """Works until it is told to stop, like a container that needs minutes."""

    def __init__(self) -> None:
        self.started = threading.Event()
        self.stopped = threading.Event()

    def open(self, stop: threading.Event) -> WaitingParser:
        self.stop = stop
        return self

    def parse(self, _content: bytes, _media_type: str) -> ParsedDocument:
        self.started.set()
        assert self.stop.wait(20)
        self.stopped.set()
        raise ProcessingStoppedError


@pytest.fixture
def env(tmp_path: Path) -> Iterator[Environment]:
    environment = Environment(tmp_path / "main")
    yield environment
    environment.engine.dispose()


def activities_of(env: Environment, open_parser: Any = None) -> DocumentIngestionActivities:
    return DocumentIngestionActivities(
        env.repository, env.objects, fixture_intake(), open_parser or (lambda _stop: env.parser)
    )


def receive(env: Environment, content: bytes = DIGITAL) -> IngestionRequest:
    version = version_of(content)
    env.use_case().receive(SCOPE, version, content)
    return IngestionRequest(
        "evt_1", SCOPE.tenant_id, SCOPE.patient_id, "doc_1", "v1", version.content_sha256
    )


def run(
    env: Environment, step: str, request: IngestionRequest, open_parser: Any = None
) -> IngestionOutcome:
    activity: Callable[[IngestionRequest], Awaitable[IngestionOutcome]]
    activity = getattr(activities_of(env, open_parser), step)

    async def scenario() -> IngestionOutcome:
        return await ActivityEnvironment().run(activity, request)

    return asyncio.run(scenario())


def test_the_two_activities_end_like_the_direct_ingestion(env: Environment, tmp_path: Path) -> None:
    calm = Environment(tmp_path / "calm")
    calm.ingest(DIGITAL)
    request = receive(env)
    assert run(env, "parse_document", request) == INCOMPLETE
    assert run(env, "chunk_document", request) == UNEMBEDDED
    assert env.stored() == calm.stored()
    calm.engine.dispose()


def test_a_repeated_activity_writes_nothing_and_does_not_parse_again(env: Environment) -> None:
    request = receive(env)
    run(env, "parse_document", request)
    parsed = env.stored()
    assert run(env, "parse_document", request) == INCOMPLETE
    assert env.stored() == parsed
    run(env, "chunk_document", request)
    done = env.stored()
    assert [run(env, step, request) for step in STEPS] == [UNEMBEDDED, UNEMBEDDED]
    assert env.stored() == done
    assert env.parser.calls == 1


@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize(
    "changes",
    [
        {"tenant_id": "tenant_beta"},
        {"patient_id": "patient_syn_02"},
        {"version_id": "v2"},
        {"content_sha256": "0" * 64},
    ],
    ids=lambda changes: next(iter(changes)),
)
def test_each_activity_refuses_what_is_not_in_its_scope(
    env: Environment, step: str, changes: dict[str, str]
) -> None:
    request = receive(env)
    if step == "chunk_document":
        run(env, "parse_document", request)
    before, calls = env.stored(), env.parser.calls
    with pytest.raises(ApplicationError) as caught:
        run(env, step, replace(request, **changes))
    assert caught.value.type == "not_found"
    assert env.stored() == before
    assert env.parser.calls == calls


def test_a_hostile_file_is_a_result_and_not_an_error(env: Environment) -> None:
    request = receive(env, (H2 / "hostile/active_script.pdf").read_bytes())
    outcome = run(env, "parse_document", request)
    assert (outcome.state, outcome.reason) == (DocumentState.FAILED, "script")
    assert env.parser.calls == 0


def test_an_outage_can_be_retried_and_the_retry_continues(env: Environment) -> None:
    request = receive(env)
    env.parser.answer = UpstreamUnavailableError()
    with pytest.raises(ApplicationError) as caught:
        run(env, "parse_document", request)
    assert caught.value.type == "upstream_unavailable"
    assert caught.value.type not in NOT_RETRIED
    env.parser.answer = None
    assert run(env, "parse_document", request) == INCOMPLETE


def test_a_cancelled_activity_stops_the_parser_first_and_writes_nothing(env: Environment) -> None:
    request, parser = receive(env), WaitingParser()
    before = env.stored()
    activity = activities_of(env, parser.open).parse_document

    async def scenario() -> None:
        environment = ActivityEnvironment()
        running = asyncio.create_task(environment.run(activity, request))
        assert await asyncio.to_thread(parser.started.wait, 20)
        environment.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running
        assert parser.stopped.is_set()

    asyncio.run(scenario())
    assert env.stored() == before


def test_a_long_step_sends_heartbeats(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(execution, "HEARTBEAT_SECONDS", 0.01)
    beats = 0
    enough = threading.Event()

    def count(*_details: object) -> None:
        nonlocal beats
        beats += 1
        if beats == 3:
            enough.set()

    async def activity() -> bool:
        return await execution.run_blocking(lambda _stop: enough.wait(20))

    environment = ActivityEnvironment()
    environment.on_heartbeat = count
    assert asyncio.run(environment.run(activity))


def test_every_limit_is_set_and_the_heartbeat_fits_in_it() -> None:
    assert RETRY.maximum_attempts == 8
    assert HEARTBEAT_TIMEOUT.total_seconds() >= 3 * execution.HEARTBEAT_SECONDS
    # Inspection, parser and removal of the container.
    assert PARSE_TIMEOUT.total_seconds() > 30 + 300 + 30
    assert CHUNK_TIMEOUT.total_seconds() > 30


def test_a_worker_without_a_parser_image_does_not_start(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(worker, "Settings", lambda: Settings(parser_image=None))
    monkeypatch.setattr(worker, "route_temporal_logs", lambda: None)
    with pytest.raises(SystemExit) as caught:
        worker.main()
    assert caught.value.code == 1
    event = json.loads(capsys.readouterr().out)
    assert (event["event"], event["error_type"]) == (
        "document_worker_cannot_start",
        "ValidationError",
    )
