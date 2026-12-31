// @vitest-environment node
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, expect, it } from "vitest";

import { evaluationHandlers, fixtureComparisons } from "../../fixtures/evaluations";
import type { Estimate, EvaluationComparison, MetricComparison } from "./evaluationComparison";
import { createEvaluationsApi, type EvaluationsApi } from "./evaluations";

const server = setupServer(...evaluationHandlers);
let api: EvaluationsApi;

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
  api = createEvaluationsApi("http://api.test");
});
afterEach(() => {
  server.resetHandlers();
});
afterAll(() => {
  server.close();
});

const [comparison] = fixtureComparisons;
const [metric] = comparison?.metrics ?? [];
if (!comparison || metric?.outcome.kind !== "estimate") throw new Error("Missing fixture");
const { outcome } = metric;
const { baseline, challenger, plan } = comparison;

const compareWith = (body: EvaluationComparison) => {
  server.use(http.get("*/v1/evaluations/:id/comparison", () => HttpResponse.json(body)));
  return api.compare(challenger.evaluation_id, baseline.evaluation_id);
};
const withMetric = (changes: Partial<MetricComparison>): EvaluationComparison => ({
  ...comparison,
  metrics: [{ ...metric, ...changes }],
});
const withEstimate = (changes: Partial<Estimate>) =>
  withMetric({ outcome: { ...outcome, ...changes } });
const blocked = withMetric({ outcome: { kind: "not_comparable", obstacles: ["held_out_split"] } });

it("reads both directions of a comparison, with nothing lost", async () => {
  for (const item of fixtureComparisons) {
    const { challenger: after, baseline: before } = item;
    expect(await api.compare(after.evaluation_id, before.evaluation_id)).toEqual(item);
  }
});

it("answers an unknown baseline with not found", async () => {
  await expect(api.compare(challenger.evaluation_id, "invented")).rejects.toMatchObject({
    kind: "not-found",
  });
});

it.each<[string, EvaluationComparison]>([
  [
    "the same pair the other way round",
    { ...comparison, baseline: challenger, challenger: baseline },
  ],
  ["a win with an interval that includes zero", withEstimate({ won: true })],
  [
    "a win that the correction took away",
    withEstimate({ gain: 0.1, low: 0.05, high: 0.2, adjusted_p_value: 0.06, won: true }),
  ],
  ["a hidden win", withEstimate({ gain: 0.1, low: 0.05, high: 0.2, won: false })],
  ["a corrected p-value below the original", withEstimate({ adjusted_p_value: 0.0001 })],
  ["an interval that ends before it starts", withEstimate({ low: 0.5 })],
  ["an estimate from too few clusters", withEstimate({ clusters: plan.minimum_clusters - 1 })],
  [
    "an estimate that hides an error",
    withMetric({ challenger_counts: { ...metric.challenger_counts, error: 1 } }),
  ],
  [
    "too few clusters when there are enough",
    withMetric({
      outcome: { kind: "no_estimate", reason: "too_few_clusters", clusters: 20, pairs: 20 },
    }),
  ],
  ["more metrics than planned", { ...comparison, plan: { ...plan, comparisons: 6 } }],
  [
    "a gain between two datasets",
    { ...comparison, baseline: { ...baseline, dataset_version: "fixtures-0" } },
  ],
  [
    "a gain between a measured and a simulated side",
    { ...comparison, baseline: { ...baseline, origin: "measured" } },
  ],
  [
    "a gain of a candidate over itself",
    {
      ...comparison,
      baseline: { ...baseline, candidate_sha256: challenger.candidate_sha256 },
    },
  ],
  [
    "a gain on the held-out split",
    {
      ...comparison,
      baseline: { ...baseline, split: "test" },
      challenger: { ...challenger, split: "test" },
    },
  ],
  [
    "different splits that the answer does not name",
    { ...blocked, challenger: { ...challenger, split: "test" } },
  ],
])("refuses %s", async (_, body) => {
  await expect(compareWith(body)).rejects.toMatchObject({ kind: "contract" });
});

it("accepts the held-out split when it shows no gain", async () => {
  const locked = {
    ...blocked,
    baseline: { ...baseline, split: "test" },
    challenger: { ...challenger, split: "test" },
  };
  expect(await compareWith(locked)).toEqual(locked);
});
