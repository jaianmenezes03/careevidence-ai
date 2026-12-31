// @vitest-environment node
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, expect, it } from "vitest";

import { evaluationHandlers, failuresOf, fixtureEvaluations } from "../../fixtures/evaluations";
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

const partial = fixtureEvaluations.find(
  (item) => item.evaluation_id === "eval_syn_fixture_partial",
);
if (!partial) throw new Error("Missing fixture");
const failures = failuresOf(partial);
const low = failures.items.find((item) => item.metric_id === "retrieval.recall_at_k");
const error = failures.items.find((item) => item.status === "error");
if (!low || !error) throw new Error("Missing fixture");

it("reads every failure, with nothing lost", async () => {
  for (const evaluation of fixtureEvaluations) {
    expect(await api.failures(evaluation.evaluation_id)).toEqual(failuresOf(evaluation));
  }
});

it("agrees with the counts and the named cases of each decision", () => {
  for (const evaluation of fixtureEvaluations) {
    const { items } = failuresOf(evaluation);
    for (const check of evaluation.decision.gates.flatMap((gate) => gate.checks)) {
      const own = items.filter((item) => item.metric_id === check.metric_id);
      const lowCases = own.filter((item) => item.status === "success").map((item) => item.case_id);
      if (check.rule === "perfect") expect(lowCases).toEqual(check.imperfect);
      // The metrics of a whole set have no case.
      if (!check.metric_id.startsWith("requirements.")) {
        expect(own.filter((item) => item.status === "error")).toHaveLength(
          check.status_counts.error,
        );
      }
    }
  }
});

it("answers an unknown evaluation with not found", async () => {
  await expect(api.failures("invented")).rejects.toMatchObject({ kind: "not-found" });
});

it.each<[string, object]>([
  ["the failures of another evaluation", { ...failures, evaluation_id: "other" }],
  ["a named case of the held-out split", { ...failures, split: "test" }],
  ["an error with a value", { ...failures, items: [{ ...error, value: 0 }] }],
  ["an error without a reason", { ...failures, items: [{ ...error, reason_code: null }] }],
  ["a low score without a value", { ...failures, items: [{ ...low, value: null }] }],
  ["the best score as a failure", { ...failures, items: [{ ...low, value: 1 }] }],
  [
    "the best score of a metric where lower is better",
    { ...failures, items: [{ ...low, direction: "lower", value: 0 }] },
  ],
  ["one count without the other", { ...failures, items: [{ ...low, denominator: null }] }],
  ["a metric that did not apply", { ...failures, items: [{ ...error, status: "not_applicable" }] }],
  ["a repeated result", { ...failures, items: [low, low] }],
])("refuses %s", async (_, body) => {
  server.use(http.get("*/v1/evaluations/:id/failures", () => HttpResponse.json(body)));
  await expect(api.failures(failures.evaluation_id)).rejects.toMatchObject({ kind: "contract" });
});

it("accepts the held-out split when it names nothing", async () => {
  const locked = { ...failures, split: "test", items: [] };
  server.use(http.get("*/v1/evaluations/:id/failures", () => HttpResponse.json(locked)));
  expect(await api.failures(failures.evaluation_id)).toEqual(locked);
});
