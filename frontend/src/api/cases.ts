import createClient from "openapi-fetch";
import { z } from "zod";

import { ApiError, errorFromResponse } from "./errors";
import type { components, paths } from "./generated/schema";

export type Case = components["schemas"]["CaseDTO"];
export type CasePage = components["schemas"]["CaseListResponse"];
export type RequirementCounts = components["schemas"]["RequirementCountsDTO"];
export type RunStatus = components["schemas"]["RunStatus"];
/** The server decides the queue of each case; the browser only asks for one. */
export type Queue = components["schemas"]["Queue"];
export type RunRequest = components["schemas"]["CreateRunRequest"];
export type RunAccepted = components["schemas"]["RunAcceptedResponse"];

export interface CaseFilters {
  queue?: Queue;
  policy_family?: string;
}

export const runStatusSchema = z.enum([
  "QUEUED",
  "RUNNING",
  "AWAITING_REVIEW",
  "FINALIZED",
  "REJECTED",
  "CANCELLED",
  "FAILED",
]) satisfies z.ZodType<RunStatus>;

export const requirementStatusSchema = z.enum([
  "PRESENT",
  "MISSING",
  "CONTRADICTORY",
  "UNVERIFIED",
]) satisfies z.ZodType<components["schemas"]["RequirementStatus"]>;

const caseSchema = z.object({
  case_id: z.string(),
  tenant_id: z.string(),
  patient_id: z.string(),
  service_request_ref: z.string(),
  policy_family: z.string(),
  /** Null when no record names the requested service. */
  request_title: z.string().nullable(),
  created_at: z.string(),
  /** The run that "run_status" is about. Both are null when the case has none. */
  latest_run_id: z.string().nullable(),
  run_status: runStatusSchema.nullable(),
  /** Null until a run has a draft. Never shown as zero. */
  requirements: z
    .object({
      present: z.number(),
      missing: z.number(),
      contradictory: z.number(),
      unverified: z.number(),
    })
    .nullable(),
  /** Of the patient, so two cases of one patient have the same number. */
  document_count: z.number(),
  /** The run with the latest draft of the case. */
  draft_run_id: z.string().nullable(),
  updated_at: z.string(),
}) satisfies z.ZodType<Case>;

const casePageSchema = z.object({
  /** The most recently updated first. */
  items: z.array(caseSchema),
  /** The number of items of this page, not of the whole list. */
  count: z.number(),
  next_after: z.string().nullable(),
  /** Cases of each queue in the authorized scope, with the policy filter applied. */
  totals: z.object({
    all: z.number(),
    needs_run: z.number(),
    running: z.number(),
    needs_evidence: z.number(),
    awaiting_review: z.number(),
    closed: z.number(),
  }),
  /** Every policy family in the authorized scope, whatever the filters. */
  policy_families: z.array(z.string()),
}) satisfies z.ZodType<CasePage>;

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
  /** One page. "after" is the "next_after" of the page before, with the same filters. */
  list(filters?: CaseFilters, after?: string | null, signal?: AbortSignal): Promise<CasePage>;
  get(caseId: string, signal?: AbortSignal): Promise<Case>;
  /** Reuse the key only to retry the same command. A new command needs a new key. */
  createRun(caseId: string, request: RunRequest, idempotencyKey: string): Promise<RunAccepted>;
}

export function createCasesApi(baseUrl: string, headers: Record<string, string> = {}): CasesApi {
  const client = createClient<paths>({ baseUrl, headers });
  const abortable = (signal?: AbortSignal) => (signal ? { signal } : {});
  return {
    list: (filters = {}, after = null, signal) =>
      unwrap(
        client.GET("/v1/cases", {
          params: { query: { ...filters, ...(after === null ? {} : { after }) } },
          ...abortable(signal),
        }),
        casePageSchema,
        signal,
      ),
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
