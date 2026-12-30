import createClient from "openapi-fetch";

import { unwrap } from "../cases";
import { ApiError } from "../errors";
import { z } from "../zod";
import { comparisonSchema, type EvaluationComparison } from "./evaluationComparison";
import { type EvaluationFailures, failuresSchema } from "./evaluationFailures";
import {
  directionSchema,
  HELD_OUT_SPLIT,
  originSchema,
  statusCountsSchema,
} from "./evaluationParts";

// Decisions of the release gates (GAP-60). "decision" is the JSON that the command
// careevidence.evaluation.release already prints. Only the fixture build creates this client.
// operations.test.ts fails when one of the endpoints becomes real.

const sameItems = (first: string[], second: string[]) =>
  first.length === second.length && first.every((item) => second.includes(item));

const gateStatusSchema = z.enum(["pass", "fail", "inconclusive"]);

const summarySchema = z.object({
  evaluation_id: z.string(),
  candidate_id: z.string(),
  dataset_version: z.string(),
  split: z.string(),
  origin: originSchema,
  status: gateStatusSchema,
  evaluated_at: z.string(),
});
const listSchema = z.object({ items: z.array(summarySchema) });

const reasonSchema = z.enum([
  "not_perfect",
  "target_missed",
  "missing_results",
  "unscored_results",
  "too_few_scores",
  "not_covered",
  "no_planned_query",
]);

const checkSchema = z.object({
  metric_id: z.string(),
  rule: z.enum(["perfect", "mean", "report"]),
  threshold: z.number().nullable(),
  status: gateStatusSchema,
  reason: reasonSchema.nullable(),
  /** The mean of the scores, or null when there is none. Never zero for a missing score. */
  value: z.number().nullable(),
  planned: z.number(),
  missing: z.number(),
  status_counts: statusCountsSchema,
  /** Results of the same metric that another scorer gave. The check does not count them. */
  other_scorers: z.number(),
  /** Cases, or queries, below the best score. */
  imperfect: z.array(z.string()),
  /** Absent when the check counts every query. */
  queries: z.object({ wording: z.string().nullable(), channel: z.string().nullable() }).optional(),
});

const gateSchema = z.object({
  gate_id: z.string(),
  severity: z.enum(["hard", "quality"]),
  required: z.boolean(),
  status: gateStatusSchema,
  reasons: z.array(reasonSchema),
  checks: z.array(checkSchema),
  /** What the gate asks and nothing measures yet. */
  not_covered: z.array(z.string()),
});

const decisionSchema = z
  .object({
    schema_version: z.literal(1),
    status: gateStatusSchema,
    blockers: z.array(z.enum(["policy_not_frozen", "simulated_results", "not_the_release_split"])),
    refused_by: z.array(z.string()),
    undecided: z.array(z.string()),
    policy_id: z.string(),
    policy_version: z.number(),
    policy_status: z.enum(["provisional", "frozen"]),
    policy_sha256: z.string(),
    plan_sha256: z.string(),
    results_sha256: z.string(),
    origin: originSchema,
    dataset_version: z.string(),
    split: z.string(),
    candidate_id: z.string(),
    candidate_sha256: z.string(),
    gates: z.array(gateSchema),
  })
  // A summary that hides a refused gate or a blocker is refused whole.
  .refine((decision) => {
    const { gates, blockers, refused_by: refused, undecided, status } = decision;
    const named = (wanted: string) =>
      gates.filter((gate) => gate.required && gate.status === wanted).map((gate) => gate.gate_id);
    const expected =
      refused.length > 0
        ? "fail"
        : undecided.length > 0 || blockers.length > 0
          ? "inconclusive"
          : "pass";
    return (
      status === expected &&
      sameItems(refused, named("fail")) &&
      sameItems(undecided, named("inconclusive")) &&
      blockers.includes("policy_not_frozen") === (decision.policy_status !== "frozen") &&
      blockers.includes("simulated_results") === (decision.origin !== "measured")
    );
  }, "The status does not fit the gates or the blockers")
  // The held-out split stays locked (ADR-013): a list of its failures would help to tune on it.
  .refine(
    ({ split, gates }) =>
      split !== HELD_OUT_SPLIT ||
      gates.every((gate) => gate.checks.every((check) => check.imperfect.length === 0)),
    "The held-out split names a case",
  );

const evaluationSchema = z
  .object({
    evaluation_id: z.string(),
    evaluated_at: z.string(),
    decision: decisionSchema,
    /** From the metric catalog, because a target of a metric means nothing without it. */
    directions: z.record(z.string(), directionSchema),
  })
  .refine(
    ({ decision, directions }) =>
      decision.gates.every((gate) => gate.checks.every((check) => check.metric_id in directions)),
    "A metric has no direction",
  );

export type EvaluationList = z.infer<typeof listSchema>;
export type EvaluationSummary = z.infer<typeof summarySchema>;
export type Evaluation = z.infer<typeof evaluationSchema>;
export type Decision = z.infer<typeof decisionSchema>;
export type Gate = z.infer<typeof gateSchema>;
export type GateCheck = z.infer<typeof checkSchema>;
export type GateStatus = z.infer<typeof gateStatusSchema>;
export type GateReason = z.infer<typeof reasonSchema>;

interface ProposedPaths {
  "/v1/evaluations": {
    get: { responses: { 200: { content: { "application/json": EvaluationList } } } };
  };
  "/v1/evaluations/{eval_id}": {
    get: {
      parameters: { path: { eval_id: string } };
      responses: { 200: { content: { "application/json": Evaluation } } };
    };
  };
  "/v1/evaluations/{eval_id}/failures": {
    get: {
      parameters: { path: { eval_id: string } };
      responses: { 200: { content: { "application/json": EvaluationFailures } } };
    };
  };
  "/v1/evaluations/{eval_id}/comparison": {
    get: {
      parameters: { path: { eval_id: string }; query: { baseline: string } };
      responses: { 200: { content: { "application/json": EvaluationComparison } } };
    };
  };
}

export interface EvaluationsApi {
  list(signal?: AbortSignal): Promise<EvaluationList>;
  /** Refuses the decision of another evaluation. */
  get(evaluationId: string, signal?: AbortSignal): Promise<Evaluation>;
  /** Refuses the failures of another evaluation. */
  failures(evaluationId: string, signal?: AbortSignal): Promise<EvaluationFailures>;
  /** Refuses the comparison of another pair, or of the same pair the other way round. */
  compare(
    evaluationId: string,
    baselineId: string,
    signal?: AbortSignal,
  ): Promise<EvaluationComparison>;
}

export function createEvaluationsApi(baseUrl: string): EvaluationsApi {
  const client = createClient<ProposedPaths>({ baseUrl });
  const abortable = (signal?: AbortSignal) => (signal ? { signal } : {});
  return {
    list: (signal) => unwrap(client.GET("/v1/evaluations", abortable(signal)), listSchema, signal),
    get: async (evaluationId, signal) => {
      const evaluation = await unwrap(
        client.GET("/v1/evaluations/{eval_id}", {
          params: { path: { eval_id: evaluationId } },
          ...abortable(signal),
        }),
        evaluationSchema,
        signal,
      );
      if (evaluation.evaluation_id !== evaluationId) throw new ApiError("contract");
      return evaluation;
    },
    failures: async (evaluationId, signal) => {
      const failures = await unwrap(
        client.GET("/v1/evaluations/{eval_id}/failures", {
          params: { path: { eval_id: evaluationId } },
          ...abortable(signal),
        }),
        failuresSchema,
        signal,
      );
      if (failures.evaluation_id !== evaluationId) throw new ApiError("contract");
      return failures;
    },
    compare: async (evaluationId, baselineId, signal) => {
      const comparison = await unwrap(
        client.GET("/v1/evaluations/{eval_id}/comparison", {
          params: { path: { eval_id: evaluationId }, query: { baseline: baselineId } },
          ...abortable(signal),
        }),
        comparisonSchema,
        signal,
      );
      const { baseline, challenger } = comparison;
      if (challenger.evaluation_id !== evaluationId || baseline.evaluation_id !== baselineId) {
        throw new ApiError("contract");
      }
      return comparison;
    },
  };
}
