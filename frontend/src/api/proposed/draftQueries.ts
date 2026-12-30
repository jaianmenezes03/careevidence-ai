import { queryOptions } from "@tanstack/react-query";

import type { DraftsApi } from "./drafts";

const WAIT_FOR_REVISION_MS = 10_000;

export const draftQueries = {
  draft: (api: DraftsApi, workspaceId: string, caseId: string, runId: string) =>
    queryOptions({
      queryKey: [workspaceId, "draft", caseId, runId] as const,
      queryFn: ({ signal }) => api.get(caseId, runId, signal),
      // While a new revision is prepared. An error stops it.
      refetchInterval: ({ state }) =>
        state.status === "success" && ["QUEUED", "RUNNING"].includes(state.data?.status ?? "")
          ? WAIT_FOR_REVISION_MS
          : false,
    }),
};
