"""Record the histories that ``tests/unit/test_workflow_replay.py`` replays.

Needs ``uv run poe temporal-up``, with no other worker running. Name the histories, for example
``uv run poe temporal-record-history document_ingestion``. Record a new file only when the
workflow changes on purpose and no run started with the old code is still open.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

from temporalio import activity
from temporalio.client import Client
from temporalio.worker import Worker

from careevidence.adapters.config import Settings
from careevidence.adapters.temporal import TemporalWorkflowStarter
from careevidence.domain.documents import DocumentState
from careevidence.domain.ingestion_runs import IngestionRequest
from careevidence.workers.temporal import build_worker, connect
from careevidence.workflows.document_ingestion import (
    CHUNK_DOCUMENT,
    DOCUMENT_QUEUE,
    PARSE_DOCUMENT,
    IngestionOutcome,
)
from careevidence.workflows.platform_probe import PlatformProbeWorkflow, ProbeRequest

TARGET = Path(__file__).resolve().parents[2] / "tests/fixtures/temporal"


def without_stack_traces(node: Any) -> Any:
    """Drop stack traces: they hold local paths and replay does not read them."""
    if isinstance(node, dict):
        return {k: without_stack_traces(v) for k, v in node.items() if k != "stackTrace"}
    if isinstance(node, list):
        return [without_stack_traces(item) for item in node]
    return node


async def record_probe(client: Client) -> str:
    run_id = f"platform-probe-{uuid4()}"
    async with build_worker(client, run_id):
        handle = await client.start_workflow(
            PlatformProbeWorkflow.run,
            ProbeRequest(run_id, failures_before_success=1, commands_expected=2),
            id=run_id,
            task_queue=run_id,
        )
        for command_id in ("command-1", "command-1", "command-2"):
            await handle.signal(PlatformProbeWorkflow.submit_command, command_id)
        await handle.result()
        return (await handle.fetch_history()).to_json()


@activity.defn(name=PARSE_DOCUMENT)
async def parsed(_request: IngestionRequest) -> IngestionOutcome:
    return IngestionOutcome(DocumentState.INCOMPLETE)


@activity.defn(name=CHUNK_DOCUMENT)
async def chunked(_request: IngestionRequest) -> IngestionOutcome:
    return IngestionOutcome(DocumentState.UNEMBEDDED)


async def record_ingestion(client: Client) -> str:
    """Replay reads only the commands and results, so the activities do no work here."""
    request = IngestionRequest(
        event_id=f"evt_{uuid4().hex}",
        tenant_id="tenant_alpha",
        patient_id="patient_syn_01",
        document_id="doc_1",
        version_id="v1",
        content_sha256="a" * 64,
    )
    documents = Worker(client, task_queue=DOCUMENT_QUEUE, activities=[parsed, chunked])
    async with build_worker(client, request.run_id), documents:
        await TemporalWorkflowStarter(client, request.run_id).start(request)
        handle = client.get_workflow_handle(request.run_id)
        await handle.result()
        return (await handle.fetch_history()).to_json()


RECORDERS = {"platform_probe": record_probe, "document_ingestion": record_ingestion}


async def record(name: str) -> str:
    return await RECORDERS[name](await connect(Settings(), role="recorder"))


def main() -> None:
    names = sys.argv[1:]
    if not names or set(names) - set(RECORDERS):
        sys.exit(f"Name the histories to record: {', '.join(RECORDERS)}")
    for name in names:
        history = without_stack_traces(json.loads(asyncio.run(record(name))))
        target = TARGET / f"{name}.json"
        target.write_text(json.dumps(history, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"{target}: {len(history['events'])} events")


if __name__ == "__main__":
    main()
