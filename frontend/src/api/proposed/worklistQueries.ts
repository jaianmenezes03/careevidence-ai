import { queryOptions } from "@tanstack/react-query";

import type { WorklistApi, WorklistFilters } from "./worklist";

export const worklistKeys = {
  all: (workspaceId: string) => [workspaceId, "worklist"] as const,
  list: (workspaceId: string, filters: WorklistFilters) =>
    [workspaceId, "worklist", "list", filters] as const,
  detail: (workspaceId: string, caseId: string) =>
    [workspaceId, "worklist", "case", caseId] as const,
};

export const worklistQueries = {
  list: (api: WorklistApi, workspaceId: string, filters: WorklistFilters) =>
    queryOptions({
      queryKey: worklistKeys.list(workspaceId, filters),
      queryFn: ({ signal }) => api.list(filters, signal),
    }),
  detail: (api: WorklistApi, workspaceId: string, caseId: string) =>
    queryOptions({
      queryKey: worklistKeys.detail(workspaceId, caseId),
      queryFn: ({ signal }) => api.get(caseId, signal),
    }),
};
