import type { ComparisonOutcome, Estimate } from "../../api/proposed/evaluationComparison";

const isEstimate = (outcome: ComparisonOutcome): outcome is Estimate => outcome.kind === "estimate";

/** The farthest value from zero, so every drawing shares one scale with zero in the middle. */
export function findLimit(outcomes: ComparisonOutcome[]): number {
  return Math.max(
    0,
    ...outcomes
      .filter(isEstimate)
      .flatMap(({ gain, low, high }) => [gain, low, high].map(Math.abs)),
  );
}

/** Place of a value, in percent of the width. The marks at the ends stay inside the drawing. */
export function placeOf(value: number, limit: number): number {
  return limit === 0 ? 50 : 50 + (value / limit) * 48;
}
