import type { RunSnapshot } from "../api/proposed/runEvents";
import type { RunUsage, UsageEvent } from "../api/proposed/usage";
import { after } from "./caseRuns";
import { fixtureDraft } from "./drafts";

// Hand-written and illustrative: no model was called, and no price is real. The totals are written
// by hand too, so a test compares them with the sum that the client makes.

type Ledger = Pick<RunUsage, "events" | "totals" | "unknown_calls">;
type Cost = UsageEvent["cost"];
type Call = Pick<UsageEvent, "component" | "route" | "cost"> &
  Partial<Pick<UsageEvent, "retry_of" | "cached" | "input_tokens" | "output_tokens">>;

const cost = (basis: "actual" | "estimated" | "local", nanos: number, currency = "USD"): Cost => ({
  basis,
  amount_nanos: nanos,
  currency,
});

const event = (start: string, seconds: number, id: string, call: Call): UsageEvent => ({
  event_id: `usage_syn_${id}`,
  call_id: `call_syn_${id}`,
  retry_of: null,
  occurred_at: after(start, seconds),
  cached: false,
  input_tokens: null,
  output_tokens: null,
  ...call,
});

const planner: Call = {
  component: "planner",
  route: "fixture-small",
  input_tokens: 1_200,
  output_tokens: 180,
  cost: cost("actual", 468_000),
};
const timedOutEmbedding: Call = {
  component: "embedding",
  route: "fixture-embedding",
  cost: { basis: "unknown", reason_code: "provider_timeout" },
};
const embedding: Call = {
  component: "embedding",
  route: "fixture-embedding",
  input_tokens: 640,
  cost: cost("actual", 12_800),
};
const generator: Call = {
  component: "generator",
  route: "fixture-large",
  input_tokens: 3_900,
  output_tokens: 420,
  cost: cost("actual", 2_150_000),
};
const verifier: Call = {
  component: "verifier",
  route: "fixture-small",
  input_tokens: 980,
  output_tokens: 60,
  cost: cost("actual", 390_000),
};

const REVIEW = "2026-01-19T10:20:00.000Z";
const repeated = event(REVIEW, 6.1, "verifier_1", verifier);

/** A failed call with its retry, a cached call, the three kinds of cost and a repeated event. */
const reviewLedger: Ledger = {
  events: [
    event(REVIEW, 0.4, "planner", planner),
    event(REVIEW, 3.4, "embedding_1", timedOutEmbedding),
    event(REVIEW, 4.5, "embedding_2", { ...embedding, retry_of: "call_syn_embedding_1" }),
    event(REVIEW, 5.2, "reranker", {
      component: "reranker",
      route: "fixture-local-reranker",
      cost: cost("local", 150_000),
    }),
    event(REVIEW, 5.8, "generator", { ...generator, cost: cost("estimated", 2_150_000) }),
    repeated,
    event(REVIEW, 6.5, "verifier_2", { ...verifier, cached: true, cost: cost("actual", 0) }),
    repeated,
  ],
  totals: [
    { currency: "USD", basis: "actual", amount_nanos: 870_800, calls: 4 },
    { currency: "USD", basis: "estimated", amount_nanos: 2_150_000, calls: 1 },
    { currency: "USD", basis: "local", amount_nanos: 150_000, calls: 1 },
  ],
  unknown_calls: 1,
};

const runningLedger = (start: string): Ledger => ({
  events: [
    event(start, 0.4, "planner", planner),
    event(start, 3.4, "embedding_1", timedOutEmbedding),
  ],
  totals: [{ currency: "USD", basis: "actual", amount_nanos: 468_000, calls: 1 }],
  unknown_calls: 1,
});

/** Every cost is known and billed. */
const completeLedger = (start: string): Ledger => ({
  events: [
    event(start, 0.4, "planner", planner),
    event(start, 4.5, "embedding", embedding),
    event(start, 5.8, "generator", generator),
    event(start, 6.1, "verifier", verifier),
  ],
  totals: [{ currency: "USD", basis: "actual", amount_nanos: 3_020_800, calls: 4 }],
  unknown_calls: 0,
});

const twoCurrencies = (start: string): Ledger => ({
  events: [
    event(start, 0.4, "planner", planner),
    event(start, 4.5, "embedding", embedding),
    event(start, 5.8, "generator", { ...generator, cost: cost("actual", 1_900_000, "EUR") }),
    event(start, 6.1, "verifier", verifier),
  ],
  totals: [
    { currency: "USD", basis: "actual", amount_nanos: 870_800, calls: 3 },
    { currency: "EUR", basis: "actual", amount_nanos: 1_900_000, calls: 1 },
  ],
  unknown_calls: 0,
});

const ledgers: Record<string, Ledger> = {
  [fixtureDraft.run_id]: reviewLedger,
  run_syn_fixture_case_03: runningLedger(REVIEW),
  run_syn_fixture_case_04: completeLedger("2026-01-18T16:36:52.000Z"),
  run_syn_fixture_case_05: completeLedger("2026-01-17T13:10:00.000Z"),
  run_syn_fixture_case_08: twoCurrencies("2026-01-16T17:05:52.000Z"),
};

/** A run without a ledger here made no call. */
export const usageOf = ({ run_id, case_id, status, observed_at }: RunSnapshot): RunUsage => ({
  run_id,
  case_id,
  run_status: status,
  observed_at,
  pricing_version: "fixture-prices-1",
  ...(ledgers[run_id] ?? { events: [], totals: [], unknown_calls: 0 }),
});
