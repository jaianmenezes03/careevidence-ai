import createClient from "openapi-fetch";
import { z } from "zod";

import { ApiError, errorFromResponse } from "./errors";
import type { components, paths } from "./generated/schema";

/** The part of a case that the plain list reads. The rest is still in proposed/worklist.ts. */
export type Case = Pick<
  components["schemas"]["CaseDTO"],
  "case_id" | "tenant_id" | "patient_id" | "service_request_ref" | "policy_family" | "created_at"
>;
export interface CaseList extends Pick<components["schemas"]["CaseListResponse"], "count"> {
  items: Case[];
}
export type RunRequest = components["schemas"]["CreateRunRequest"];
export type RunAccepted = components["schemas"]["RunAcceptedResponse"];

export const caseSchema = z.object({
  case_id: z.string(),
  tenant_id: z.string(),
  patient_id: z.string(),
  service_request_ref: z.string(),
  policy_family: z.string(),
  created_at: z.string(),
}) satisfies z.ZodType<Case>;

const caseListSchema = z.object({
  items: z.array(caseSchema),
  count: z.number(),
}) satisfies z.ZodType<CaseList>;

const runAcceptedSchema = z.object({
  run_id: z.string(),
  case_id: z.string(),
  status: z.string(),
  policy_id: z.string(),
  as_of: z.string(),
  configuration_id: z.string(),
  draft_revision: z.number(),
  trace_id: z.string(),
  warnings: z.array(z.string()),
}) satisfies z.ZodType<RunAccepted>;

interface Result {
  data?: unknown;
  error?: unknown;
  response: Response;
}

/** Turns every outcome into validated data or an ApiError. Aborts pass through untouched. */
export async function unwrap<T>(
  request: Promise<Result>,
  schema: z.ZodType<T>,
  signal?: AbortSignal,
): Promise<T> {
  let result: Result;
  try {
    result = await request;
  } catch (cause) {
    if (signal?.aborted) throw cause;
    // A body that is not JSON also ends here; only a failed fetch is a TypeError.
    throw new ApiError(cause instanceof TypeError ? "network" : "contract", undefined, undefined, {
      cause,
    });
  }
  if (!result.response.ok) throw errorFromResponse(result.response, result.error);
  const parsed = schema.safeParse(result.data);
  if (!parsed.success) {
    throw new ApiError("contract", result.response.status, undefined, { cause: parsed.error });
  }
  return parsed.data;
}

export interface CasesApi {
  list(signal?: AbortSignal): Promise<CaseList>;
  get(caseId: string, signal?: AbortSignal): Promise<Case>;
  /** Reuse the key only to retry the same command. A new command needs a new key. */
  createRun(caseId: string, request: RunRequest, idempotencyKey: string): Promise<RunAccepted>;
}

export function createCasesApi(baseUrl: string, headers: Record<string, string> = {}): CasesApi {
  const client = createClient<paths>({ baseUrl, headers });
  const abortable = (signal?: AbortSignal) => (signal ? { signal } : {});
  return {
    list: (signal) => unwrap(client.GET("/v1/cases", abortable(signal)), caseListSchema, signal),
    get: (caseId, signal) =>
      unwrap(
        client.GET("/v1/cases/{case_id}", {
          params: { path: { case_id: caseId } },
          ...abortable(signal),
        }),
        caseSchema,
        signal,
      ),
    createRun: (caseId, request, idempotencyKey) =>
      unwrap(
        client.POST("/v1/cases/{case_id}/runs", {
          params: { path: { case_id: caseId }, header: { "Idempotency-Key": idempotencyKey } },
          body: request,
        }),
        runAcceptedSchema,
      ),
  };
}
