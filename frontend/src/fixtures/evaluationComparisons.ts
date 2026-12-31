import type {
  ComparisonOutcome,
  EvaluationComparison,
  MetricComparison,
} from "../api/proposed/evaluationComparison";
import type { Evaluation } from "../api/proposed/evaluations";

// Illustrative, written by hand. No candidate ran, and the counts are larger than those of the two
// simulated decisions, because a sample that small never has an estimate. The corrected p-values
// follow Holm over the seven comparisons of the plan, where one without a result counts as 1.

const plan: EvaluationComparison["plan"] = {
  minimum_clusters: 20,
  comparisons: 7,
  seed: 20260120,
  alpha: 0.05,
  resamples: 10_000,
};

const counts = (success: number, others: Partial<MetricComparison["baseline_counts"]> = {}) => ({
  success,
  error: 0,
  not_applicable: 0,
  skipped: 0,
  ...others,
});

/** The candidate with old context, against the clean one. */
const metrics: MetricComparison[] = [
  {
    metric_id: "temporal.context_validity",
    direction: "higher",
    baseline_counts: counts(48),
    challenger_counts: counts(48),
    outcome: {
      kind: "estimate",
      clusters: 24,
      pairs: 48,
      gain: -0.31,
      low: -0.42,
      high: -0.2,
      p_value: 0.0002,
      adjusted_p_value: 0.0014,
      won: false,
    },
  },
  {
    metric_id: "retrieval.recall_at_k",
    direction: "higher",
    baseline_counts: counts(44, { not_applicable: 4 }),
    challenger_counts: counts(44, { not_applicable: 4 }),
    outcome: {
      kind: "estimate",
      clusters: 23,
      pairs: 44,
      gain: 0.06,
      low: 0.02,
      high: 0.1,
      p_value: 0.004,
      adjusted_p_value: 0.024,
      won: true,
    },
  },
  {
    metric_id: "abstention.missed",
    direction: "lower",
    baseline_counts: counts(26, { not_applicable: 22 }),
    challenger_counts: counts(26, { not_applicable: 22 }),
    outcome: {
      kind: "estimate",
      clusters: 21,
      pairs: 26,
      gain: 0.05,
      low: 0.004,
      high: 0.1,
      p_value: 0.03,
      adjusted_p_value: 0.15,
      won: false,
    },
  },
  {
    metric_id: "retrieval.ndcg_at_k",
    direction: "higher",
    baseline_counts: counts(44, { not_applicable: 4 }),
    challenger_counts: counts(44, { not_applicable: 4 }),
    outcome: {
      kind: "estimate",
      clusters: 23,
      pairs: 44,
      gain: 0.01,
      low: -0.03,
      high: 0.05,
      p_value: 0.62,
      adjusted_p_value: 1,
      won: false,
    },
  },
  {
    metric_id: "citation.validity",
    direction: "higher",
    baseline_counts: counts(48),
    challenger_counts: counts(46, { error: 2 }),
    outcome: { kind: "no_estimate", clusters: 24, pairs: 46, reason: "missing_scores" },
  },
  {
    metric_id: "abstention.needless",
    direction: "lower",
    baseline_counts: counts(9, { not_applicable: 39 }),
    challenger_counts: counts(9, { not_applicable: 39 }),
    outcome: { kind: "no_estimate", clusters: 7, pairs: 9, reason: "too_few_clusters" },
  },
  {
    metric_id: "schema.validity",
    direction: "higher",
    baseline_counts: counts(48),
    challenger_counts: counts(48),
    outcome: { kind: "not_comparable", obstacles: ["scorer_version"] },
  },
];

function invert(outcome: ComparisonOutcome): ComparisonOutcome {
  if (outcome.kind !== "estimate") return outcome;
  const [low, high] = [-outcome.high, -outcome.low];
  const won = outcome.adjusted_p_value <= plan.alpha && low > 0;
  return { ...outcome, gain: -outcome.gain, low, high, won };
}

const sideOf = ({
  evaluation_id,
  decision: { candidate_id, candidate_sha256, origin, dataset_version, split },
}: Evaluation): EvaluationComparison["baseline"] => ({
  evaluation_id,
  candidate_id,
  candidate_sha256,
  origin,
  dataset_version,
  split,
});

/** Two cases are never enough, so nothing is estimated between the real samples. */
const tooSmall = (baseline: Evaluation, challenger: Evaluation): EvaluationComparison => ({
  baseline: sideOf(baseline),
  challenger: sideOf(challenger),
  plan,
  metrics: [
    {
      metric_id: "retrieval.recall_at_k",
      direction: "higher",
      baseline_counts: counts(1, { not_applicable: 1 }),
      challenger_counts: counts(1, { not_applicable: 1 }),
      outcome: { kind: "no_estimate", clusters: 1, pairs: 1, reason: "too_few_clusters" },
    },
  ],
});

/** The first evaluation against the second one, the other way round, and both against the third. */
export function createComparisons([first, second, third]: Evaluation[]): EvaluationComparison[] {
  if (!first || !second || !third) throw new Error("The comparisons need three evaluations");
  return [
    { baseline: sideOf(second), challenger: sideOf(first), plan, metrics },
    {
      baseline: sideOf(first),
      challenger: sideOf(second),
      plan,
      metrics: metrics.map((metric) => ({
        ...metric,
        baseline_counts: metric.challenger_counts,
        challenger_counts: metric.baseline_counts,
        outcome: invert(metric.outcome),
      })),
    },
    ...[first, second].flatMap((other) => [tooSmall(other, third), tooSmall(third, other)]),
  ];
}
