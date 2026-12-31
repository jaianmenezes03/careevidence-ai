import { queryOptions } from "@tanstack/react-query";

import type { UsageApi } from "../../api/proposed/usage";
import { isWorking } from "../../shared/runStatuses";

const ACTIVE_MS = 5_000;

export const usageQuery = (api: UsageApi, workspaceId: string, runId: string) =>
  queryOptions({
    queryKey: [workspaceId, "run-usage", runId] as const,
    queryFn: ({ signal }) => api.get(runId, signal),
    // Only a working run adds calls by itself. After an error, the person tries again.
    refetchInterval: ({ state: { data, error } }) =>
      data && !error && isWorking(data.run_status) ? ACTIVE_MS : false,
  });
