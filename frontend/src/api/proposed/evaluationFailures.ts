import { z } from "../zod";
import { directionSchema, HELD_OUT_SPLIT } from "./evaluationParts";

// The results of single cases that lowered a score, or that have none (GAP-60). The names follow
// MetricResult in careevidence.evaluation.contracts. A metric that did not apply is no failure.

const common = {
  /** One result, so a link opens the same one. */
  result_id: z.string(),
  metric_id: z.string(),
  direction: directionSchema,
  case_id: z.string(),
  /** Null when the whole case was scored. */
  query_id: z.string().nullable(),
  seed: z.number(),
  repetition: z.number(),
};

const lowScoreSchema = z.object({
  ...common,
  status: z.literal("success"),
  value: z.number(),
  /** Both, or none, when the metric does not count items. */
  numerator: z.number().nullable(),
  denominator: z.number().positive().nullable(),
  /** Why each item lowered the score. */
  findings: z.array(z.object({ reason_code: z.string(), item_id: z.string() })),
});
const noScoreSchema = z.object({
  ...common,
  status: z.enum(["error", "skipped"]),
  // An error with a value would look like a low score.
  value: z.null(),
  reason_code: z.string(),
});

const failureSchema = z
  .discriminatedUnion("status", [lowScoreSchema, noScoreSchema])
  .refine(
    (item) => item.status !== "success" || item.value !== (item.direction === "lower" ? 0 : 1),
    "The best score is no failure",
  )
  .refine(
    (item) =>
      item.status !== "success" || (item.numerator === null) === (item.denominator === null),
    "One of the two counts is missing",
  );

export const failuresSchema = z
  .object({
    evaluation_id: z.string(),
    candidate_id: z.string(),
    split: z.string(),
    items: z.array(failureSchema),
  })
  .refine(
    ({ items }) => new Set(items.map((item) => item.result_id)).size === items.length,
    "A result is repeated",
  )
  // A list of the failures of the held-out split would help to tune on it (ADR-013).
  .refine(
    ({ split, items }) => split !== HELD_OUT_SPLIT || items.length === 0,
    "The held-out split names a case",
  );

export type EvaluationFailures = z.infer<typeof failuresSchema>;
export type Failure = EvaluationFailures["items"][number];
export type FailureStatus = Failure["status"];
