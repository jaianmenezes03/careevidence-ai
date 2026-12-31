// @vitest-environment node
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, expect, it } from "vitest";

import { fixtureDraft } from "../../fixtures/drafts";
import { createRunFixtures } from "../../fixtures/runs";
import { createUsageApi, type RunUsage, type UsageApi, type UsageEvent } from "./usage";

const server = setupServer(...createRunFixtures().handlers);
const REVIEW_RUN = fixtureDraft.run_id;
let api: UsageApi;
let ledger: RunUsage;

beforeAll(async () => {
  server.listen({ onUnhandledFrame: "error" });
  api = createUsageApi("http://api.test");
  ledger = await api.get(REVIEW_RUN);
});
afterEach(() => {
  server.resetHandlers();
});
afterAll(() => {
  server.close();
});

const answer = (body: object) => {
  server.use(http.get("*/v1/runs/:id/usage", () => HttpResponse.json(body)));
  return api.get(REVIEW_RUN);
};
const change = (callId: string, values: object) => ({
  ...ledger,
  events: ledger.events.map((event) =>
    event.call_id === callId ? { ...event, ...values } : event,
  ),
});
const find = (callId: string): UsageEvent => {
  const event = ledger.events.find((item) => item.call_id === callId);
  if (!event) throw new Error("Missing fixture");
  return event;
};

it("reads the ledger of every run, whose hand-written totals fit its calls", async () => {
  for (const number of ["03", "04", "05", "06", "07", "08"]) {
    const runId = `run_syn_fixture_case_${number}`;
    expect((await api.get(runId)).run_id).toBe(runId);
  }
});

it("answers an unknown run with not found", async () => {
  await expect(api.get("invented")).rejects.toMatchObject({ kind: "not-found" });
});

it("accepts the same totals when a repeated event is left out", async () => {
  const events = ledger.events.slice(0, -1);
  expect((await answer({ ...ledger, events })).totals).toEqual(ledger.totals);
});

it("refuses a repeated event with other values, and totals that count it twice", async () => {
  const last = find("call_syn_verifier_1");
  await expect(
    answer({ ...ledger, events: [...ledger.events, { ...last, input_tokens: 1 }] }),
  ).rejects.toMatchObject({ kind: "contract" });
  const totals = ledger.totals.map((total) =>
    total.basis === "actual"
      ? { ...total, amount_nanos: total.amount_nanos + 390_000, calls: total.calls + 1 }
      : total,
  );
  await expect(answer({ ...ledger, totals })).rejects.toMatchObject({ kind: "contract" });
});

it.each<[string, () => object]>([
  ["the ledger of another run", () => ({ ...ledger, run_id: "other" })],
  [
    "one call in two events",
    () => ({
      ...ledger,
      events: [...ledger.events, { ...find("call_syn_embedding_1"), event_id: "other" }],
      unknown_calls: 2,
    }),
  ],
  ["a retry of an unknown call", () => change("call_syn_embedding_2", { retry_of: "other" })],
  [
    "a retry of another component",
    () => change("call_syn_embedding_2", { retry_of: "call_syn_planner" }),
  ],
  ["a retry of itself", () => change("call_syn_embedding_2", { retry_of: "call_syn_embedding_2" })],
  [
    "an unknown cost with an amount",
    () =>
      change("call_syn_embedding_1", {
        cost: { basis: "unknown", reason_code: "provider_timeout", amount_nanos: 0 },
      }),
  ],
  ["an unknown cost that is not counted", () => ({ ...ledger, unknown_calls: 0 })],
  ["a missing total", () => ({ ...ledger, totals: ledger.totals.slice(1) })],
  ["an estimate without a price list", () => ({ ...ledger, pricing_version: null })],
  [
    "a component that ADR-011 does not have",
    () => change("call_syn_planner", { component: "other" }),
  ],
  [
    "a part of a billionth",
    () =>
      change("call_syn_planner", { cost: { ...find("call_syn_planner").cost, amount_nanos: 0.5 } }),
  ],
])("refuses %s", async (_, body) => {
  await expect(answer(body())).rejects.toMatchObject({ kind: "contract" });
});
