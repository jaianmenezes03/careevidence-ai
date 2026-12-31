// @vitest-environment node
import { readFileSync } from "node:fs";

import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, expect, it } from "vitest";

import { evaluationHandlers, fixtureEvaluations } from "../../fixtures/evaluations";
import { createEvaluationsApi, type Evaluation, type EvaluationsApi } from "./evaluations";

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

const [refused] = fixtureEvaluations;
if (!refused) throw new Error("Missing fixture");
const { decision } = refused;
const id = refused.evaluation_id;

it("reads the unchanged output of the release command, with nothing lost", async () => {
  const { items } = await api.list();
  expect(items.map((item) => item.status)).toEqual(["fail", "inconclusive", "fail"]);
  for (const [index, item] of items.entries()) {
    expect(await api.get(item.evaluation_id)).toEqual(fixtureEvaluations[index]);
  }
});

it("uses the directions of the metric catalog", () => {
  const { metrics } = JSON.parse(readFileSync("../evals/schemas/metric_catalog.json", "utf8")) as {
    metrics: { metric_id: string; direction: string }[];
  };
  const catalog = new Map(metrics.map((metric) => [metric.metric_id, metric.direction]));
  for (const [metric, direction] of Object.entries(refused.directions)) {
    expect(direction, metric).toBe(catalog.get(metric));
  }
});

it("answers an unknown evaluation with not found", async () => {
  await expect(api.get("invented")).rejects.toMatchObject({ kind: "not-found" });
});

const withDecision = (changes: Partial<Evaluation["decision"]>): Evaluation => ({
  ...refused,
  decision: { ...decision, ...changes },
});
it.each<[string, Evaluation]>([
  ["an approval with a failed gate", withDecision({ status: "pass" })],
  [
    "a failed gate that the summary hides",
    withDecision({ refused_by: [], status: "inconclusive" }),
  ],
  ["an undecided gate that the summary hides", withDecision({ undecided: [] })],
  [
    "a provisional policy that blocks nothing",
    withDecision({ blockers: ["simulated_results", "not_the_release_split"] }),
  ],
  [
    "simulated results that block nothing",
    withDecision({ blockers: ["policy_not_frozen", "not_the_release_split"] }),
  ],
  ["a named case of the held-out split", withDecision({ split: "test" })],
  ["a metric without a direction", { ...refused, directions: {} }],
  ["another evaluation", { ...refused, evaluation_id: "eval_syn_fixture_clean" }],
])("refuses %s", async (_, body) => {
  server.use(http.get("*/v1/evaluations/:id", () => HttpResponse.json(body)));
  await expect(api.get(id)).rejects.toMatchObject({ kind: "contract" });
});

it("accepts an approval on the held-out split when nothing blocks it", async () => {
  const approved = withDecision({
    status: "pass",
    blockers: [],
    refused_by: [],
    undecided: [],
    policy_status: "frozen",
    origin: "measured",
    split: "test",
    gates: decision.gates.filter((gate) => gate.status === "pass"),
  });
  server.use(http.get("*/v1/evaluations/:id", () => HttpResponse.json(approved)));
  expect((await api.get(id)).decision.status).toBe("pass");
});
