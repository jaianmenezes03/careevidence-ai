import createClient from "openapi-fetch";
import { z } from "zod";

import { type Case, caseSchema, unwrap } from "../cases";

// What the inbox needs from GET /v1/cases and GET /v1/cases/{case_id}: GAP-10 to GAP-13 in
// docs/frontend/api-gaps.md. The real contract has these parts now, and worklist.test.ts compares
// the names. Only the fixture build creates this client until the inbox moves to the generated one.

export const runStatusSchema = z.enum([
  "QUEUED",
  "RUNNING",
  "AWAITING_REVIEW",
  "FINALIZED",
  "REJECTED",
  "CANCELLED",
  "FAILED",
]);

const requirementCountsSchema = z.object({
  present: z.number(),
  missing: z.number(),
  contradictory: z.number(),
  unverified: z.number(),
});

/** The fields a case would gain. */
export const caseWorkShape = {
  /** The latest run, or null when the case has none (GAP-16). */
  latest_run_id: z.string().nullable(),
  /** Status of the latest run, or null when the case has none. */
  run_status: runStatusSchema.nullable(),
  /** Null until a run has checked the requirements. Never shown as zero. */
  requirements: requirementCountsSchema.nullable(),
  document_count: z.number(),
  /** The run with the latest draft of the case, or null when no run has made one (GAP-16). */
  draft_run_id: z.string().nullable(),
  updated_at: z.string(),
};

const worklistCaseSchema = caseSchema.extend(caseWorkShape);

export const totalsShape = {
  all: z.number(),
  needs_run: z.number(),
  running: z.number(),
  needs_evidence: z.number(),
  awaiting_review: z.number(),
  closed: z.number(),
};

const worklistSchema = z.object({
  /** The most recently updated first. */
  items: z.array(worklistCaseSchema),
  /** Cases of each queue in the authorized scope, with the policy filter applied. */
  totals: z.object(totalsShape),
  /** Every policy family in the authorized scope, whatever the filters. */
  policy_families: z.array(z.string()),
});

export type RunStatus = z.infer<typeof runStatusSchema>;
export type RequirementCounts = z.infer<typeof requirementCountsSchema>;
export type WorklistCase = Case & z.infer<typeof worklistCaseSchema>;
export type Worklist = z.infer<typeof worklistSchema>;
/** The server decides the queue of each case; the browser only asks for one. */
export type Queue = Exclude<keyof Worklist["totals"], "all">;

export interface WorklistFilters {
  queue?: Queue;
  policy_family?: string;
}

interface Answer<T> {
  200: { content: { "application/json": T } };
}

interface ProposedPaths {
  "/v1/cases": {
    get: { parameters: { query: WorklistFilters }; responses: Answer<Worklist> };
  };
  "/v1/cases/{case_id}": {
    get: { parameters: { path: { case_id: string } }; responses: Answer<WorklistCase> };
  };
}

export interface WorklistApi {
  list(filters: WorklistFilters, signal?: AbortSignal): Promise<Worklist>;
  get(caseId: string, signal?: AbortSignal): Promise<WorklistCase>;
}

export function createWorklistApi(baseUrl: string): WorklistApi {
  const client = createClient<ProposedPaths>({ baseUrl });
  const abortable = (signal?: AbortSignal) => (signal ? { signal } : {});
  return {
    list: (filters, signal) =>
      unwrap(
        client.GET("/v1/cases", { params: { query: filters }, ...abortable(signal) }),
        worklistSchema,
        signal,
      ),
    get: (caseId, signal) =>
      unwrap(
        client.GET("/v1/cases/{case_id}", {
          params: { path: { case_id: caseId } },
          ...abortable(signal),
        }),
        worklistCaseSchema,
        signal,
      ),
  };
}
