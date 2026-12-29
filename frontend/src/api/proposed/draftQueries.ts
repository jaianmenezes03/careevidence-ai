import { queryOptions } from "@tanstack/react-query";

import type { DraftsApi } from "./drafts";

export const draftQueries = {
  draft: (api: DraftsApi, workspaceId: string, caseId: string, runId: string) =>
    queryOptions({
      queryKey: [workspaceId, "draft", caseId, runId] as const,
      queryFn: ({ signal }) => api.get(caseId, runId, signal),
    }),
  evidence: (api: DraftsApi, workspaceId: string, evidenceId: string) =>
    queryOptions({
      queryKey: [workspaceId, "evidence", evidenceId] as const,
      queryFn: ({ signal }) => api.getEvidence(evidenceId, signal),
    }),
};
