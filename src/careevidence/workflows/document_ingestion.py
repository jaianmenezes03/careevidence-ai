"""Workflow that takes one stored document version to its last ingestion state (ADR-027).

The original and its version are stored before the outbox event exists, so only parsing and
chunking are left. Requests and results hold IDs, a hash and fixed codes, because Temporal
stores them in the workflow history.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.workflow import ActivityCancellationType

with workflow.unsafe.imports_passed_through():
    from careevidence.domain.documents import DocumentState
    from careevidence.domain.errors import QuarantineReason
    from careevidence.domain.ingestion_runs import IngestionRequest

# Activities run on their own queue, because a parser needs far more memory than a workflow.
DOCUMENT_QUEUE = "document-processing"
PARSE_DOCUMENT = "parse_document"
CHUNK_DOCUMENT = "chunk_document"

# The inspection, the parser and the removal of its container may take 360 seconds together.
PARSE_TIMEOUT = timedelta(minutes=8)
CHUNK_TIMEOUT = timedelta(minutes=2)
# A dead worker is noticed after this time. A cancellation arrives with a heartbeat, so also then.
HEARTBEAT_TIMEOUT = timedelta(seconds=20)
# Repeating these cannot help: the document is not in scope, or its stored bytes are wrong.
# A dangerous or unreadable document is not an error at all, but the result ``FAILED``.
NOT_RETRIED = ("not_found", "unauthorized", "upstream_data_error")
# Waits about half an hour in total, so that a restarted database or parser is not a failure.
RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=5),
    backoff_coefficient=3.0,
    maximum_interval=timedelta(minutes=10),
    maximum_attempts=8,
    non_retryable_error_types=NOT_RETRIED,
)


@dataclass(frozen=True, slots=True)
class IngestionOutcome:
    """State of the document after a step. ``reason`` is set only for a refused one."""

    state: DocumentState
    reason: QuarantineReason | None = None


@workflow.defn
class DocumentIngestionWorkflow:
    """Parse the document, then split it."""

    @workflow.run
    async def run(self, request: IngestionRequest) -> IngestionOutcome:
        outcome = await self.parse(request)
        if outcome.state is not DocumentState.INCOMPLETE:
            return outcome
        # A step that ends before the cancellation reaches it returns its result as usual, and
        # the SDK then forgets the cancellation. It must still stop the next step.
        if workflow.cancellation_reason() is not None:
            raise asyncio.CancelledError
        return await self.chunk(request)

    async def parse(self, request: IngestionRequest) -> IngestionOutcome:
        return await self._step(PARSE_DOCUMENT, request, PARSE_TIMEOUT)

    async def chunk(self, request: IngestionRequest) -> IngestionOutcome:
        return await self._step(CHUNK_DOCUMENT, request, CHUNK_TIMEOUT)

    async def _step(
        self, name: str, request: IngestionRequest, timeout: timedelta
    ) -> IngestionOutcome:
        outcome: IngestionOutcome = await workflow.execute_activity(
            name,
            request,
            result_type=IngestionOutcome,
            task_queue=DOCUMENT_QUEUE,
            start_to_close_timeout=timeout,
            heartbeat_timeout=HEARTBEAT_TIMEOUT,
            retry_policy=RETRY,
            # A cancelled run ends only after its parser container is gone.
            cancellation_type=ActivityCancellationType.WAIT_CANCELLATION_COMPLETED,
        )
        return outcome
