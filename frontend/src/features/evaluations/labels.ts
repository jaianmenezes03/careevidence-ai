import type {
  Decision,
  EvaluationSummary,
  GateCheck,
  GateReason,
  GateStatus,
} from "../../api/proposed/evaluations";
import type { BadgeTone } from "../../shared/ui/Badge";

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

/** All the digits that matter, so a value just below its target never looks equal to it. */
export const formatScore = (value: number) =>
  value.toLocaleString("en-US", { maximumFractionDigits: 10 });

export function ruleText(
  { rule, threshold }: GateCheck,
  direction: "higher" | "lower" | undefined,
): string {
  if (rule === "perfect") return "Every score has to be the best possible";
  if (rule === "report" || threshold === null) return "Only has to be measured";
  return `Mean of at ${direction === "lower" ? "most" : "least"} ${formatScore(threshold)}`;
}
