import { queryOptions } from "@tanstack/react-query";

import type { RetrievalApi, RetrievalRequest } from "../../api/proposed/retrieval";

export const retrievalQueries = {
  options: (api: RetrievalApi, workspaceId: string) =>
    queryOptions({
      queryKey: [workspaceId, "retrieval-options"] as const,
      queryFn: ({ signal }) => api.options(signal),
    }),
  result: (api: RetrievalApi, workspaceId: string, request: RetrievalRequest) =>
    queryOptions({
      queryKey: [
        workspaceId,
        "retrieval-result",
        request.caseId,
        request.queryId,
        request.variant,
      ] as const,
      queryFn: ({ signal }) => api.result(request, signal),
    }),
};
