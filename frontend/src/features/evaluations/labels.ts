import type {
  Decision,
  EvaluationSummary,
  GateCheck,
  GateReason,
  GateStatus,
} from "../../api/proposed/evaluations";
import type { ComparisonOutcome, Obstacle } from "../../api/proposed/evaluationComparison";
import type { BadgeTone } from "../../shared/ui/Badge";

type NoEstimate = Extract<ComparisonOutcome, { kind: "no_estimate" }>;

export const gateStatuses: Record<GateStatus, { label: string; tone: BadgeTone }> = {
  pass: { label: "Passed", tone: "success" },
  fail: { label: "Failed", tone: "danger" },
  inconclusive: { label: "Inconclusive", tone: "warning" },
};

export const decisionTexts: Record<GateStatus, string> = {
  pass: "Every required gate passed.",
  fail: "At least one required gate failed, so this candidate is refused.",
  inconclusive: "No required gate failed, but this candidate cannot be approved.",
};

export const blockerTexts: Record<Decision["blockers"][number], string> = {
  policy_not_frozen: "The targets are provisional. Nobody can be approved before they are frozen.",
  simulated_results: "The results were written by hand. No candidate ran.",
  not_the_release_split: "The cases are not the ones reserved for a release.",
};

export const reasonTexts: Record<GateReason, string> = {
  not_perfect: "At least one score is not the best possible",
  target_missed: "The mean missed the target",
  missing_results: "Some planned results are missing",
  unscored_results: "Some results have an error or were skipped",
  too_few_scores: "There are too few scores",
  not_covered: "Nobody measures a part of this gate yet",
  no_planned_query: "The plan has no query of this kind",
};

export const originLabels: Record<EvaluationSummary["origin"], string> = {
  measured: "Measured",
  simulated: "Simulated",
};

export const noEstimateTexts: Record<NoEstimate["reason"], string> = {
  missing_scores: "At least one case has no score on one side. Leaving it out could favor a side.",
  too_few_clusters: "There are fewer independent groups than the plan asks for.",
};

export const obstacleTexts: Record<Obstacle, string> = {
  origin: "One side was measured and the other was simulated",
  dataset_version: "The dataset versions are different",
  split: "The splits are different",
  metric_version: "The versions of the metric are different",
  scorer_engine: "The scorers are different",
  scorer_version: "The versions of the scorer are different",
  scorer_config_sha256: "The scorer had another configuration",
  judge_model_revision: "The judge models are different",
  judge_prompt_sha256: "The prompts of the judge are different",
  same_candidate: "Both sides are the same candidate",
  unpaired_results: "The two sides did not run the same cases",
  held_out_split: "The test split is locked, so it shows no comparison",
};

/** All the digits that matter, so a value just below its target never looks equal to it. */
export const formatScore = (value: number) =>
  value.toLocaleString("en-US", { maximumFractionDigits: 10 });

/** The sign is always there, because it says which side is better. */
export const formatGain = (value: number) =>
  value.toLocaleString("en-US", { maximumFractionDigits: 10, signDisplay: "exceptZero" });

/** Zeros are left out, except for the number of scores. */
export function countsText(counts: GateCheck["status_counts"]): string {
  const others = [
    [counts.error, "with an error"],
    [counts.skipped, "skipped"],
    [counts.not_applicable, "not applicable"],
  ] as const;
  return [
    `${String(counts.success)} scored`,
    ...others.filter(([count]) => count > 0).map(([count, label]) => `${String(count)} ${label}`),
  ].join(", ");
}

export function ruleText(
  { rule, threshold }: GateCheck,
  direction: "higher" | "lower" | undefined,
): string {
  if (rule === "perfect") return "Every score has to be the best possible";
  if (rule === "report" || threshold === null) return "Only has to be measured";
  return `Mean of at ${direction === "lower" ? "most" : "least"} ${formatScore(threshold)}`;
}
