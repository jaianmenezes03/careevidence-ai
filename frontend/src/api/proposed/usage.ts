import createClient from "openapi-fetch";

import { unwrap } from "../cases";
import { ApiError } from "../errors";
import { z } from "../zod";
import { runStatusSchema } from "./worklist";

// The usage ledger of one run (part of GAP-70): every call to a model, with its cost. Only the
// fixture build creates this client. operations.test.ts fails when the endpoint becomes real.

/** The labels of ADR-011, in the order of the work. */
export const usageComponents = [
  "planner",
  "embedding",
  "reranker",
  "generator",
  "verifier",
] as const;

/** Billed by the provider, computed from a price list, or a share of a local machine. */
export const costBases = ["actual", "estimated", "local"] as const;

// Billionths of the currency. Whole numbers, so a sum is exact.
const nanosSchema = z.number().int().nonnegative();
const currencySchema = z.string().regex(/^[A-Z]{3}$/);
const countSchema = z.number().int().nonnegative();

const costSchema = z.discriminatedUnion("basis", [
  z.object({ basis: z.enum(costBases), amount_nanos: nanosSchema, currency: currencySchema }),
  // Strict, so an unknown cost never comes with an amount, not even zero.
  z.strictObject({ basis: z.literal("unknown"), reason_code: z.string() }),
]);

const eventSchema = z.object({
  /** The same event can arrive more than once, and counts once. */
  event_id: z.string(),
  /** Each call to a model has its own, also a retry. */
  call_id: z.string(),
  /** The call that this one repeats after a failure. */
  retry_of: z.string().nullable(),
  component: z.enum(usageComponents),
  /** The approved alias of the model. */
  route: z.string(),
  occurred_at: z.string(),
  /** The answer, or a part of it, came from a cache. */
  cached: z.boolean(),
  input_tokens: countSchema.nullable(),
  output_tokens: countSchema.nullable(),
  cost: costSchema,
});

const totalSchema = z.object({
  currency: currencySchema,
  basis: z.enum(costBases),
  amount_nanos: nanosSchema,
  /** How many calls are in the amount. */
  calls: z.number().int().positive(),
});

export type UsageEvent = z.infer<typeof eventSchema>;
export type UsageTotal = z.infer<typeof totalSchema>;
export type UsageComponent = UsageEvent["component"];
export type CostBasis = UsageTotal["basis"];

/** The calls of a ledger, without the events that arrived again. */
export const uniqueCalls = (events: UsageEvent[]): UsageEvent[] => [
  ...new Map(events.map((event) => [event.event_id, event])).values(),
];

/** One total for each currency and basis. Two currencies are never added. */
export function addCosts(calls: UsageEvent[]): UsageTotal[] {
  const totals = new Map<string, UsageTotal>();
  for (const { cost } of calls) {
    if (cost.basis === "unknown") continue;
    const { currency, basis, amount_nanos } = cost;
    const key = `${currency}/${basis}`;
    const total = totals.get(key) ?? { currency, basis, amount_nanos: 0, calls: 0 };
    totals.set(key, {
      ...total,
      amount_nanos: total.amount_nanos + amount_nanos,
      calls: total.calls + 1,
    });
  }
  return [...totals.values()];
}

const totalKeys = (totals: UsageTotal[]) =>
  totals
    .map(({ currency, basis, amount_nanos, calls }) =>
      [currency, basis, amount_nanos, calls].join("/"),
    )
    .sort()
    .join();

export const usageSchema = z
  .object({
    run_id: z.string(),
    case_id: z.string(),
    /** A run that has not ended can still add calls. */
    run_status: runStatusSchema,
    observed_at: z.string(),
    /** The price list behind the estimates, or null when there is none. */
    pricing_version: z.string().nullable(),
    events: z.array(eventSchema),
    totals: z.array(totalSchema),
    /** Calls whose cost nobody knows. They are in no total. */
    unknown_calls: countSchema,
  })
  .refine(({ events }) => {
    const byId = new Map(uniqueCalls(events).map((event) => [event.event_id, event]));
    return events.every(
      (event) => JSON.stringify(event) === JSON.stringify(byId.get(event.event_id)),
    );
  }, "An event arrived again with other values")
  .refine(({ events }) => {
    const calls = uniqueCalls(events);
    return new Set(calls.map((call) => call.call_id)).size === calls.length;
  }, "A call is counted twice")
  .refine(({ events }) => {
    const calls = new Map(events.map((event) => [event.call_id, event]));
    return events.every(
      ({ call_id, retry_of, component }) =>
        retry_of === null || (retry_of !== call_id && calls.get(retry_of)?.component === component),
    );
  }, "A retry repeats no known call")
  .refine(
    ({ pricing_version, events }) =>
      pricing_version !== null || events.every(({ cost }) => cost.basis !== "estimated"),
    "An estimate has no price list",
  )
  // The screen never shows a total that its own calls do not explain.
  .refine(({ events, totals, unknown_calls }) => {
    const calls = uniqueCalls(events);
    return (
      totalKeys(totals) === totalKeys(addCosts(calls)) &&
      unknown_calls === calls.filter(({ cost }) => cost.basis === "unknown").length
    );
  }, "The totals do not fit the calls");

export type RunUsage = z.infer<typeof usageSchema>;

interface ProposedPaths {
  "/v1/runs/{run_id}/usage": {
    get: {
      parameters: { path: { run_id: string } };
      responses: { 200: { content: { "application/json": RunUsage } } };
    };
  };
}

export interface UsageApi {
  /** Refuses the ledger of another run. */
  get(runId: string, signal?: AbortSignal): Promise<RunUsage>;
}

export function createUsageApi(baseUrl: string): UsageApi {
  const client = createClient<ProposedPaths>({ baseUrl });
  return {
    get: async (runId, signal) => {
      const usage = await unwrap(
        client.GET("/v1/runs/{run_id}/usage", {
          params: { path: { run_id: runId } },
          ...(signal ? { signal } : {}),
        }),
        usageSchema,
        signal,
      );
      if (usage.run_id !== runId) throw new ApiError("contract");
      return usage;
    },
  };
}
