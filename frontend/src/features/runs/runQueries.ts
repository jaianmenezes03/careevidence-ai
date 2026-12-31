import { queryOptions } from "@tanstack/react-query";

import { ApiError } from "../../api/errors";
import type { RunsApi } from "../../api/proposed/runs";
import type { RunStatus } from "../../api/proposed/worklist";
import { isWorking } from "../../shared/runStatuses";
import { addLaterEvents, loadRun } from "./loadRun";
import type { RunState } from "./runState";

const ACTIVE_MS = 5_000;
const SLOW_MS = 30_000;

/** Time until the next check, or false when the run has ended. */
export function pollingInterval(status: RunStatus): number | false {
  switch (status) {
    case "QUEUED":
    case "RUNNING":
      return ACTIVE_MS;
    case "AWAITING_REVIEW":
      // A person may take days.
      return SLOW_MS;
    case "FINALIZED":
    case "REJECTED":
    case "CANCELLED":
    case "FAILED":
      return false;
  }
}

export const runKey = (workspaceId: string, runId: string) => [workspaceId, "run", runId] as const;

/** While the events arrive live, a slow check still notices one that was lost at the end. */
export function nextCheck(
  data: RunState | undefined,
  error: Error | null,
  isLive = false,
): number | false {
  // A temporary failure is tried again. Any other one waits for the person.
  if (error) return error instanceof ApiError && error.canRetry ? SLOW_MS : false;
  if (!data) return false;
  return isLive && isWorking(data.run.status) ? SLOW_MS : pollingInterval(data.run.status);
}

export const runQuery = (api: RunsApi, workspaceId: string, runId: string, isLive: boolean) => {
  const queryKey = runKey(workspaceId, runId);
  return queryOptions({
    queryKey,
    queryFn: async ({ client, signal }) => {
      const read = () => client.getQueryData<RunState>(queryKey);
      return addLaterEvents(await loadRun(api, runId, read(), signal), read());
    },
    refetchInterval: ({ state: { data, error } }) => nextCheck(data, error, isLive),
  });
};
