import { mutationOptions, QueryClient, queryOptions } from "@tanstack/react-query";

import type { CasesApi, RunRequest } from "./cases";
import { ApiError } from "./errors";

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
  list: (workspaceId: string) => [workspaceId, "cases"] as const,
  detail: (workspaceId: string, caseId: string) => [workspaceId, "case", caseId] as const,
  startRun: (workspaceId: string, caseId: string) => [workspaceId, "start-run", caseId] as const,
};

export const caseQueries = {
  list: (api: CasesApi, workspaceId: string) =>
    queryOptions({
      queryKey: caseKeys.list(workspaceId),
      queryFn: ({ signal }) => api.list(signal),
    }),
  detail: (api: CasesApi, workspaceId: string, caseId: string) =>
    queryOptions({
      queryKey: caseKeys.detail(workspaceId, caseId),
      queryFn: ({ signal }) => api.get(caseId, signal),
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
