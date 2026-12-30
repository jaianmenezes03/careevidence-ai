import { expect, it } from "vitest";

import type { RunSnapshot } from "../../api/proposed/runEvents";
import { recordedStart } from "../../fixtures/runEvents";
import { usageOf } from "../../fixtures/usage";
import { formatCost, summarizeCosts } from "./costs";

const summaryOf = (run: Partial<RunSnapshot>) =>
  summarizeCosts(usageOf({ ...recordedStart, ...run }));
const review = summaryOf({ status: "AWAITING_REVIEW" });

it("counts a repeated event once, and a retry as a call of its own", () => {
  expect(review.calls).toHaveLength(7);
  expect(review.repeated).toBe(1);
  const embedding = review.components.find((item) => item.component === "embedding");
  expect(embedding).toMatchObject({ calls: 2, retries: 1, unknown: 1 });
});

it("joins the bars of a currency into its total", () => {
  const bars = review.components.flatMap(({ costs }) => costs.flatMap(({ parts }) => parts));
  let end = 0;
  for (const { start, share } of bars) {
    expect(start).toBeCloseTo(end, 10);
    end = start + share;
  }
  expect(end).toBeCloseTo(1, 10);
  expect(bars.reduce((total, part) => total + part.nanos, 0)).toBe(review.currencies[0]?.nanos);
});

it("keeps two currencies apart", () => {
  const { currencies, components } = summaryOf({ run_id: "run_syn_fixture_case_08" });
  expect(currencies.map(({ currency, nanos }) => [currency, nanos])).toEqual([
    ["USD", 870_800],
    ["EUR", 1_900_000],
  ]);
  const generator = components.find((item) => item.component === "generator");
  // The only bar in euros is the whole of the euros.
  expect(generator?.costs).toMatchObject([
    { currency: "EUR", parts: [{ basis: "actual", start: 0, share: 1 }] },
  ]);
});

it("is partial with an unknown cost, or while the run can add calls", () => {
  const run_id = "run_syn_fixture_case_05";
  expect(summaryOf({ run_id, status: "FINALIZED" }).isPartial).toBe(false);
  expect(summaryOf({ run_id, status: "RUNNING" }).isPartial).toBe(true);
  expect(summaryOf({ status: "FINALIZED" }).isPartial).toBe(true);
});

it("shows a kind of cost without calls as missing, never as zero", () => {
  const { currencies } = summaryOf({ run_id: "run_syn_fixture_case_05" });
  expect(currencies[0]?.byBasis).toEqual({ actual: 3_020_800, estimated: null, local: null });
});

it("never rounds a small cost to zero", () => {
  expect(formatCost(1, "USD")).toMatch(/^USD\s0\.000000001$/);
  expect(formatCost(0, "USD")).toMatch(/^USD\s0\.00$/);
});
