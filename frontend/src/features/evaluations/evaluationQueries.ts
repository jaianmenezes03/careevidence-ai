import { queryOptions } from "@tanstack/react-query";

import type { EvaluationsApi } from "../../api/proposed/evaluations";

export const evaluationQueries = {
  list: (api: EvaluationsApi, workspaceId: string) =>
    queryOptions({
      queryKey: [workspaceId, "evaluations"] as const,
      queryFn: ({ signal }) => api.list(signal),
    }),
  detail: (api: EvaluationsApi, workspaceId: string, evaluationId: string) =>
    queryOptions({
      queryKey: [workspaceId, "evaluation", evaluationId] as const,
      queryFn: ({ signal }) => api.get(evaluationId, signal),
    }),
};
