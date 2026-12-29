"""Behavior every workflow starter must have. Provide ``starter`` and ``close`` fixtures."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable

from careevidence.domain.ingestion_runs import IngestionRequest, WorkflowState
from careevidence.domain.ports import WorkflowStarterPort

type Close = Callable[[str], Awaitable[None]]


def new_request() -> IngestionRequest:
    """Use fresh IDs, so a live server never carries state between tests."""
    return IngestionRequest(
        event_id=f"evt_{uuid.uuid4().hex}",
        tenant_id="tenant_alpha",
        patient_id=f"patient_{uuid.uuid4().hex}",
        document_id=f"doc_{uuid.uuid4().hex}",
        version_id="v1",
        content_sha256="a" * 64,
    )


class WorkflowStarterContract:
    def test_unknown_run_is_missing(self, starter: WorkflowStarterPort) -> None:
        assert asyncio.run(starter.state(new_request().run_id)) is WorkflowState.MISSING

    def test_starting_again_while_open_keeps_the_same_workflow(
        self, starter: WorkflowStarterPort, close: Close
    ) -> None:
        async def scenario() -> None:
            request = new_request()
            await asyncio.gather(*(starter.start(request) for _ in range(5)))
            assert await starter.state(request.run_id) is WorkflowState.OPEN
            # One close is enough, so there was one workflow.
            await close(request.run_id)
            assert await starter.state(request.run_id) is WorkflowState.FAILED

        asyncio.run(scenario())

    def test_starting_again_after_it_closed_does_not_open_another(
        self, starter: WorkflowStarterPort, close: Close
    ) -> None:
        async def scenario() -> None:
            request = new_request()
            await starter.start(request)
            await close(request.run_id)
            await starter.start(request)
            assert await starter.state(request.run_id) is WorkflowState.FAILED

        asyncio.run(scenario())
