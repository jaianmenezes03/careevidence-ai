import {
  addCosts,
  type CostBasis,
  costBases,
  type RunUsage,
  uniqueCalls,
  type UsageComponent,
  usageComponents,
  type UsageEvent,
} from "../../api/proposed/usage";
import { hasEnded } from "../../shared/runStatuses";

export interface CostPart {
  basis: CostBasis;
  nanos: number;
  /** Where the bar starts and how long it is, as shares of the known total of the currency. */
  start: number;
  share: number;
}

export interface ComponentCost {
  currency: string;
  nanos: number;
  parts: CostPart[];
}

export interface ComponentUsage {
  component: UsageComponent;
  calls: number;
  retries: number;
  cached: number;
  unknown: number;
  /** One for each currency. Empty when no cost is known. */
  costs: ComponentCost[];
}

export interface CurrencyTotal {
  currency: string;
  nanos: number;
  /** Null when no call has this kind of cost, which is not the same as zero. */
  byBasis: Record<CostBasis, number | null>;
}

export interface CostSummary {
  calls: UsageEvent[];
  repeated: number;
  /** A cost is unknown, or the run can still add calls. */
  isPartial: boolean;
  currencies: CurrencyTotal[];
  /** Only the components with a call, in the order of the work. */
  components: ComponentUsage[];
}

const sum = (values: number[]) => values.reduce((total, value) => total + value, 0);

export function summarizeCosts(usage: RunUsage): CostSummary {
  const calls = uniqueCalls(usage.events);
  const currencies = [...new Set(usage.totals.map((total) => total.currency))].map(
    (currency): CurrencyTotal => {
      const own = usage.totals.filter((total) => total.currency === currency);
      const of = (basis: CostBasis) =>
        own.find((total) => total.basis === basis)?.amount_nanos ?? null;
      return {
        currency,
        nanos: sum(own.map((total) => total.amount_nanos)),
        byBasis: { actual: of("actual"), estimated: of("estimated"), local: of("local") },
      };
    },
  );

  // Each bar starts where the one before it ended, so together they make the total.
  const ends = new Map<string, number>();
  const components = usageComponents.flatMap((component): ComponentUsage[] => {
    const own = calls.filter((call) => call.component === component);
    if (own.length === 0) return [];
    const totals = addCosts(own);
    const costs = currencies.flatMap(({ currency, nanos: whole }): ComponentCost[] => {
      const inCurrency = totals.filter((total) => total.currency === currency);
      if (inCurrency.length === 0) return [];
      const parts = costBases.flatMap((basis): CostPart[] => {
        const nanos = inCurrency.find((total) => total.basis === basis)?.amount_nanos;
        if (nanos === undefined) return [];
        const start = ends.get(currency) ?? 0;
        ends.set(currency, start + nanos);
        const share = (value: number) => (whole > 0 ? value / whole : 0);
        return [{ basis, nanos, start: share(start), share: share(nanos) }];
      });
      return [{ currency, nanos: sum(parts.map((part) => part.nanos)), parts }];
    });
    return [
      {
        component,
        calls: own.length,
        retries: own.filter((call) => call.retry_of !== null).length,
        cached: own.filter((call) => call.cached).length,
        unknown: own.filter((call) => call.cost.basis === "unknown").length,
        costs,
      },
    ];
  });

  return {
    calls,
    repeated: usage.events.length - calls.length,
    isPartial: usage.unknown_calls > 0 || !hasEnded(usage.run_status),
    currencies,
    components,
  };
}

/** Every digit, because a rounded small cost would look like zero. */
export const formatCost = (nanos: number, currency: string) =>
  new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
    currencyDisplay: "code",
    minimumFractionDigits: 2,
    maximumFractionDigits: 9,
  }).format(nanos / 1e9);

/** "1 call" or "3 calls". */
export const countCalls = (count: number) => `${String(count)} ${count === 1 ? "call" : "calls"}`;
