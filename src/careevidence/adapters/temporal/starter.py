"""Start ingestion workflows on Temporal."""

from __future__ import annotations

from dataclasses import asdict
from datetime import timedelta

from temporalio.client import Client, WorkflowExecutionStatus
from temporalio.common import WorkflowIDConflictPolicy, WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.service import RPCError, RPCStatusCode

from careevidence.domain.errors import UpstreamUnavailableError
from careevidence.domain.ingestion_runs import IngestionRequest, WorkflowState

# Started by name, so that the dispatcher never loads workflow code.
INGESTION_WORKFLOW = "DocumentIngestionWorkflow"
RPC_TIMEOUT = timedelta(seconds=10)

_CLOSED = {
    WorkflowExecutionStatus.COMPLETED: WorkflowState.COMPLETED,
    WorkflowExecutionStatus.CANCELED: WorkflowState.CANCELED,
    WorkflowExecutionStatus.FAILED: WorkflowState.FAILED,
    WorkflowExecutionStatus.TERMINATED: WorkflowState.FAILED,
    WorkflowExecutionStatus.TIMED_OUT: WorkflowState.FAILED,
}


class TemporalWorkflowStarter:
    """Implements ``WorkflowStarterPort``.

    The workflow ID is the opaque run ID. No memo, search attribute or summary is set, because
    they are readable by everyone who can list workflows and no codec encrypts them.
    """

    def __init__(self, client: Client, task_queue: str) -> None:
        self._client = client
        self._task_queue = task_queue

    async def start(self, request: IngestionRequest) -> None:
        try:
            await self._client.start_workflow(
                INGESTION_WORKFLOW,
                asdict(request),
                id=request.run_id,
                task_queue=self._task_queue,
                id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE,
                id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
                rpc_timeout=RPC_TIMEOUT,
            )
        except WorkflowAlreadyStartedError:
            return  # It ran and closed. The reconciler records how it ended.
        except RPCError:
            raise UpstreamUnavailableError("The workflow engine is unavailable.") from None

    async def state(self, run_id: str) -> WorkflowState:
        handle = self._client.get_workflow_handle(run_id)
        try:
            description = await handle.describe(rpc_timeout=RPC_TIMEOUT)
        except RPCError as error:
            if error.status is RPCStatusCode.NOT_FOUND:
                return WorkflowState.MISSING
            raise UpstreamUnavailableError("The workflow engine is unavailable.") from None
        if description.status is None:
            return WorkflowState.OPEN
        return _CLOSED.get(description.status, WorkflowState.OPEN)
