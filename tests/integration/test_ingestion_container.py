"""The ingestion workflow with the real parser container. A missing service is a failure.

It needs what ``test_ingestion.py`` needs, and ``uv run poe temporal-up``. The workflow
``Document Parser`` runs it.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from uuid import uuid4

import pytest
from temporalio.client import WorkflowFailureError
from temporalio.exceptions import CancelledError

from careevidence.domain.documents import DocumentState
from careevidence.workflows.document_ingestion import IngestionOutcome
from tests.integration.conftest import PostgresDatabase
from tests.integration.ingestion_support import (
    DOCUMENT,
    Platform,
    open_client,
    result_of,
    wait_for,
)
from tests.integration.processes import docker
from tests.integration.test_docling import TAG

pytestmark = pytest.mark.integration

WORKER = "careevidence.workers.documents"


def _parsers(*options: str) -> str:
    return docker("ps", "--quiet", "--filter", "name=careevidence-parser-", *options)


def test_cancelling_removes_the_container_and_the_worker_goes_on(
    postgres: PostgresDatabase, tmp_path: Path
) -> None:
    platform = Platform(postgres, f"ingestion-{uuid4().hex}", tmp_path)
    image = docker("image", "inspect", "--format", "{{.Id}}", TAG)

    async def scenario() -> None:
        client = await open_client()
        cancelled = platform.receive(DOCUMENT)
        with (
            platform.workflow_worker(),
            platform.document_worker(WORKER, CAREEVIDENCE_PARSER_IMAGE=image),
        ):
            handle = await platform.dispatch(client, cancelled)
            await wait_for(_parsers, "a parser container starts")
            # The parser needs less time than a cancellation. A paused one cannot finish first.
            docker("pause", _parsers())
            await handle.cancel()
            with pytest.raises(WorkflowFailureError) as caught:
                await result_of(handle)
            assert isinstance(caught.value.cause, CancelledError)
            assert _parsers("--all") == ""

            finished = platform.receive(DOCUMENT)
            other = await platform.dispatch(client, finished)
            assert await result_of(other) == IngestionOutcome(DocumentState.UNEMBEDDED)
        await platform.reconcile(client)
        assert _parsers("--all") == ""
        assert platform.effects(cancelled)["version"] == [("INCOMPLETE", None)]
        assert platform.effects(cancelled)["runs"] == [("CANCELED",)]
        assert platform.effects(finished)["runs"] == [("SUCCEEDED",)]

    asyncio.run(scenario())
