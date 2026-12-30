import { z } from "../zod";
import {
  directionSchema,
  HELD_OUT_SPLIT,
  originSchema,
  statusCountsSchema,
} from "./evaluationParts";

// Comparison of two candidates, computed by the server (GAP-60). The names follow
// careevidence.evaluation.comparison and promotion. The browser never computes a gain.

const sideSchema = z.object({
  evaluation_id: z.string(),
  candidate_id: z.string(),
  candidate_sha256: z.string(),
  origin: originSchema,
  dataset_version: z.string(),
  split: z.string(),
});

/** Fixed before any score is seen (ADR-037). */
const planSchema = z.object({
  minimum_clusters: z.number(),
  /** Size of the whole family, also with the comparisons of other candidates. */
  comparisons: z.number(),
  seed: z.number(),
  alpha: z.number(),
  resamples: z.number(),
});

const obstacleSchema = z.enum([
  "origin",
  "dataset_version",
  "split",
  "metric_version",
  "scorer_engine",
  "scorer_version",
  "scorer_config_sha256",
  "judge_model_revision",
  "judge_prompt_sha256",
  "same_candidate",
  "unpaired_results",
  "held_out_split",
]);

const sample = {
  /** Independent groups of cases. Each one weighs the same. */
  clusters: z.number(),
  pairs: z.number(),
};

const outcomeSchema = z.discriminatedUnion("kind", [
  z.object({
    kind: z.literal("estimate"),
    ...sample,
    /** Positive is always better, also for a metric where lower is better. */
    gain: z.number(),
    low: z.number(),
    high: z.number(),
    p_value: z.number(),
    adjusted_p_value: z.number(),
    won: z.boolean(),
  }),
  z.object({
    kind: z.literal("no_estimate"),
    ...sample,
    reason: z.enum(["missing_scores", "too_few_clusters"]),
  }),
  z.object({ kind: z.literal("not_comparable"), obstacles: z.array(obstacleSchema).min(1) }),
]);

const metricSchema = z.object({
  metric_id: z.string(),
  direction: directionSchema,
  baseline_counts: statusCountsSchema,
  challenger_counts: statusCountsSchema,
  outcome: outcomeSchema,
});

type Side = z.infer<typeof sideSchema>;
type Plan = z.infer<typeof planSchema>;
type Metric = z.infer<typeof metricSchema>;
export type Obstacle = z.infer<typeof obstacleSchema>;

/** What stops the comparison of every metric, whatever the server says about each one. */
function commonObstacles(baseline: Side, challenger: Side): Obstacle[] {
  const obstacles: Obstacle[] = (["origin", "dataset_version", "split"] as const).filter(
    (name) => baseline[name] !== challenger[name],
  );
  if (baseline.candidate_sha256 === challenger.candidate_sha256) obstacles.push("same_candidate");
  if ([baseline.split, challenger.split].includes(HELD_OUT_SPLIT)) obstacles.push("held_out_split");
  return obstacles;
}

/** An estimate that hides a missing score, a small sample or a lost test is refused. */
function followsPlan({ outcome, baseline_counts, challenger_counts }: Metric, plan: Plan) {
  if (outcome.kind === "not_comparable") return true;
  const enough = outcome.clusters >= plan.minimum_clusters;
  if (outcome.kind === "no_estimate") return outcome.reason === "missing_scores" || !enough;
  const complete = [baseline_counts, challenger_counts].every(
    (counts) => counts.error === 0 && counts.skipped === 0,
  );
  return (
    enough &&
    complete &&
    outcome.low <= outcome.high &&
    outcome.adjusted_p_value >= outcome.p_value &&
    outcome.won === (outcome.adjusted_p_value <= plan.alpha && outcome.low > 0)
  );
}

export const comparisonSchema = z
  .object({
    baseline: sideSchema,
    challenger: sideSchema,
    plan: planSchema,
    metrics: z.array(metricSchema),
  })
  .refine(({ baseline, challenger, metrics }) => {
    const common = commonObstacles(baseline, challenger);
    return metrics.every(({ outcome }) =>
      outcome.kind === "not_comparable"
        ? common.every((obstacle) => outcome.obstacles.includes(obstacle))
        : common.length === 0,
    );
  }, "The two sides cannot be compared")
  .refine(
    ({ metrics, plan }) => metrics.every((metric) => followsPlan(metric, plan)),
    "An outcome does not fit the plan or its counts",
  )
  .refine(
    ({ metrics, plan }) => metrics.length <= plan.comparisons,
    "A comparison was not planned",
  );

export type EvaluationComparison = z.infer<typeof comparisonSchema>;
export type MetricComparison = Metric;
export type ComparisonOutcome = Metric["outcome"];
export type Estimate = Extract<ComparisonOutcome, { kind: "estimate" }>;
