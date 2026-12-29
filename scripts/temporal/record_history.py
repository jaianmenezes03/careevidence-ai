"""Record the history that ``tests/unit/test_workflow_replay.py`` replays.

Needs ``uv run poe temporal-up``. Record a new file only when the workflow changes on purpose
and no run started with the old code is still open.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from careevidence.adapters.config import Settings
from careevidence.workers.temporal import build_worker, connect
from careevidence.workflows.platform_probe import PlatformProbeWorkflow, ProbeRequest

TARGET = Path(__file__).resolve().parents[2] / "tests/fixtures/temporal/platform_probe.json"


def without_stack_traces(node: Any) -> Any:
    """Drop stack traces: they hold local paths and replay does not read them."""
    if isinstance(node, dict):
        return {k: without_stack_traces(v) for k, v in node.items() if k != "stackTrace"}
    if isinstance(node, list):
        return [without_stack_traces(item) for item in node]
    return node


async def record() -> str:
    client = await connect(Settings(), role="recorder")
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


def main() -> None:
    history = without_stack_traces(json.loads(asyncio.run(record())))
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(json.dumps(history, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{TARGET}: {len(history['events'])} events")


if __name__ == "__main__":
    main()
