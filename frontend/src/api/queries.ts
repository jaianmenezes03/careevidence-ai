import {
  infiniteQueryOptions,
  mutationOptions,
  QueryClient,
  queryOptions,
} from "@tanstack/react-query";

import type { CaseFilters, CasesApi, RunRequest } from "./cases";
import { ApiError } from "./errors";
import type { EvidenceApi } from "./evidence";

const MAX_RETRIES = 2;

export function shouldRetry(failures: number, error: Error): boolean {
  return failures < MAX_RETRIES && error instanceof ApiError && error.canRetry;
}

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { retry: shouldRetry }, mutations: { retry: shouldRetry } },
  });
}

/** Every key starts with the workspace, so data never crosses from one to another. */
export const caseKeys = {
  /** The list and every case, which change together. */
  all: (workspaceId: string) => [workspaceId, "cases"] as const,
  list: (workspaceId: string, filters: CaseFilters = {}) =>
    [workspaceId, "cases", "list", filters] as const,
  detail: (workspaceId: string, caseId: string) => [workspaceId, "cases", "case", caseId] as const,
  startRun: (workspaceId: string, caseId: string) => [workspaceId, "start-run", caseId] as const,
};

export const caseQueries = {
  list: (api: CasesApi, workspaceId: string, filters: CaseFilters) =>
    infiniteQueryOptions({
      queryKey: caseKeys.list(workspaceId, filters),
      queryFn: ({ pageParam, signal }) => api.list(filters, pageParam, signal),
      initialPageParam: null as string | null,
      getNextPageParam: (page) => page.next_after,
    }),
  detail: (api: CasesApi, workspaceId: string, caseId: string) =>
    queryOptions({
      queryKey: caseKeys.detail(workspaceId, caseId),
      queryFn: ({ signal }) => api.get(caseId, signal),
    }),
};

/** The run is in each key: a copy read in another run would leave no trace in the audit of this one. */
export const evidenceQueries = {
  detail: (api: EvidenceApi, workspaceId: string, evidenceId: string, runId: string | null) =>
    queryOptions({
      queryKey: [workspaceId, "evidence", evidenceId, runId] as const,
      queryFn: ({ signal }) => api.get(evidenceId, runId, signal),
    }),
  content: (
    api: EvidenceApi,
    workspaceId: string,
    documentId: string,
    versionId: string,
    runId: string | null,
  ) =>
    queryOptions({
      queryKey: [workspaceId, "document", documentId, versionId, runId] as const,
      queryFn: ({ signal }) => api.getContent(documentId, versionId, runId, signal),
      // A version never changes, and each read of it is a download and an audit record. Lost access
      // is still noticed, because the document is shown only inside its evidence.
      staleTime: Infinity,
    }),
};

export interface CreateRunCommand {
  caseId: string;
  request: RunRequest;
  /** Created when the user confirms, so automatic retries send the same key. */
  idempotencyKey: string;
}

export function newRunCommand(caseId: string, request: RunRequest): CreateRunCommand {
  return { caseId, request, idempotencyKey: crypto.randomUUID() };
}

export const createRunMutation = (api: CasesApi, workspaceId: string, caseId: string) =>
  mutationOptions({
    mutationKey: caseKeys.startRun(workspaceId, caseId),
    // Kept until the page is reloaded: the key of an unanswered command, and the accepted run.
    gcTime: Infinity,
    // Offline, it fails at once instead of starting a run by itself later.
    networkMode: "always",
    mutationFn: ({ caseId, request, idempotencyKey }: CreateRunCommand) =>
      api.createRun(caseId, request, idempotencyKey),
  });
