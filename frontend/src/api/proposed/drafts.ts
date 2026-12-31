import createClient from "openapi-fetch";

import { unwrap } from "../cases";
import { ApiError } from "../errors";
import { contentSchema } from "../evidence";
import { z } from "../zod";
import { runStatusSchema } from "./worklist";

// The draft of a run (GAP-22), its review (GAP-23) and export (GAP-24). The shapes follow spec 6.3
// and 10.3. Only the fixture build creates this client. operations.test.ts fails when one of the
// endpoints becomes real.

export const requirementStatusSchema = z.enum([
  "PRESENT",
  "MISSING",
  "CONTRADICTORY",
  "UNVERIFIED",
]);

const requirementSchema = z.object({
  requirement_id: z.string(),
  status: requirementStatusSchema,
  summary: z.string(),
  evidence_ids: z.array(z.string()),
  /** Null when there is no citation to check. */
  verification: z
    .object({
      locator_valid: z.boolean(),
      scope_valid: z.boolean(),
      applicability_valid: z.boolean(),
      /** Not in the spec example. Null when nobody checked it. */
      supported: z.boolean().nullable(),
    })
    .nullable(),
});

const decisionSchema = z.enum(["ACCEPT_DRAFT", "REQUEST_CORRECTION", "REJECT_DRAFT"]);

const draftSchema = z.object({
  run_id: z.string(),
  case_id: z.string(),
  status: runStatusSchema,
  draft_revision: z.number(),
  requirements: z.array(requirementSchema),
  warnings: z.array(z.string()),
  /** Decided by the server for this actor and revision. The browser never works it out. */
  review: z.object({
    allowed_decisions: z.array(decisionSchema),
    /** Why the draft cannot be accepted. */
    blockers: z.array(z.object({ requirement_id: z.string().nullable(), reason: z.string() })),
    can_export: z.boolean(),
  }),
});

const reviewResultSchema = z.object({
  run_id: z.string(),
  /** The revision the decision is about. */
  draft_revision: z.number(),
  decision: decisionSchema,
  status: runStatusSchema,
  reviewed_at: z.string(),
});

export type Requirement = z.infer<typeof requirementSchema>;
export type RequirementStatus = Requirement["status"];
export type Verification = NonNullable<Requirement["verification"]>;
export type Draft = z.infer<typeof draftSchema>;
export type ReviewDecision = z.infer<typeof decisionSchema>;
export type ReviewResult = z.infer<typeof reviewResultSchema>;

export type CorrectionReason =
  "WRONG_STATUS" | "WRONG_CITATION" | "SOURCE_NOT_CONSIDERED" | "WRONG_SUMMARY";

export interface Correction {
  requirement_id: string;
  reason: CorrectionReason;
  note: string;
}

export type ReviewRequest = {
  /** The revision the person has read. The server answers 409 when it is not the current one. */
  expected_draft_revision: number;
} & (
  | { decision: "ACCEPT_DRAFT" }
  | { decision: "REQUEST_CORRECTION"; corrections: Correction[] }
  | { decision: "REJECT_DRAFT"; reason: string }
);

interface Answer<T> {
  200: { content: { "application/json": T } };
}

interface ProposedPaths {
  "/v1/runs/{run_id}/draft": {
    get: { parameters: { path: { run_id: string } }; responses: Answer<Draft> };
  };
  "/v1/runs/{run_id}/review": {
    post: {
      parameters: { path: { run_id: string }; header: { "Idempotency-Key": string } };
      requestBody: { content: { "application/json": ReviewRequest } };
      responses: Answer<ReviewResult>;
    };
  };
  "/v1/runs/{run_id}/export": {
    get: {
      parameters: { path: { run_id: string } };
      responses: { 200: { content: { "application/json": ArrayBuffer } } };
    };
  };
}

export interface DraftsApi {
  /** Refuses the draft of another case, so an edited address never mixes two cases. */
  get(caseId: string, runId: string, signal?: AbortSignal): Promise<Draft>;
  /** Reuse the key only to retry the same decision. */
  review(runId: string, request: ReviewRequest, idempotencyKey: string): Promise<ReviewResult>;
  /** The reviewed draft as a JSON file, with the exact bytes of the server. */
  getExport(runId: string): Promise<ArrayBuffer>;
}

export function createDraftsApi(baseUrl: string): DraftsApi {
  const client = createClient<ProposedPaths>({ baseUrl });
  const abortable = (signal?: AbortSignal) => (signal ? { signal } : {});
  return {
    get: async (caseId, runId, signal) => {
      const draft = await unwrap(
        client.GET("/v1/runs/{run_id}/draft", {
          params: { path: { run_id: runId } },
          ...abortable(signal),
        }),
        draftSchema,
        signal,
      );
      if (draft.case_id !== caseId) throw new ApiError("not-found");
      return draft;
    },
    review: (runId, request, idempotencyKey) =>
      unwrap(
        client.POST("/v1/runs/{run_id}/review", {
          params: { path: { run_id: runId }, header: { "Idempotency-Key": idempotencyKey } },
          body: request,
        }),
        reviewResultSchema,
      ),
    getExport: (runId) =>
      unwrap(
        client.GET("/v1/runs/{run_id}/export", {
          params: { path: { run_id: runId } },
          parseAs: "arrayBuffer",
        }),
        contentSchema,
      ),
  };
}
