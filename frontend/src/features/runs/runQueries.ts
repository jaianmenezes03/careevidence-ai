import { queryOptions } from "@tanstack/react-query";

import { ApiError } from "../../api/errors";
import type { RunsApi } from "../../api/proposed/runs";
import type { RunStatus } from "../../api/proposed/worklist";
import { loadRun } from "./loadRun";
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

export function nextCheck(data: RunState | undefined, error: Error | null): number | false {
  // A temporary failure is tried again. Any other one waits for the person.
  if (error) return error instanceof ApiError && error.canRetry ? SLOW_MS : false;
  return data ? pollingInterval(data.run.status) : false;
}

export const runQuery = (api: RunsApi, workspaceId: string, runId: string) => {
  const queryKey = [workspaceId, "run", runId] as const;
  return queryOptions({
    queryKey,
    queryFn: ({ client, signal }) =>
      loadRun(api, runId, client.getQueryData<RunState>(queryKey), signal),
    refetchInterval: ({ state: { data, error } }) => nextCheck(data, error),
  });
};
