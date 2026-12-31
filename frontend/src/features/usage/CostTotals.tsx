import { costBases, type RunUsage } from "../../api/proposed/usage";
import { hasEnded } from "../../shared/runStatuses";
import { Badge } from "../../shared/ui/Badge";
import { countCalls, type CostSummary, formatCost } from "./costs";
import { basisLabels } from "./labels";

interface CostTotalsProps {
  usage: RunUsage;
  summary: CostSummary;
}

/** The total of each currency, and what it is made of. */
export function CostTotals({ usage, summary: { currencies, isPartial } }: CostTotalsProps) {
  const { unknown_calls: unknown, run_status: status } = usage;
  return (
    <section aria-labelledby="total" className="mb-8">
      <div className="mb-2 flex flex-wrap items-center gap-3">
        <h2 id="total">Total</h2>
        {isPartial && <Badge tone="warning">Partial</Badge>}
      </div>
      {unknown > 0 && (
        <p>
          The cost of {countCalls(unknown)} is unknown, so the run cost at least what is shown here.
        </p>
      )}
      {!hasEnded(status) && <p>The run has not ended, so it can still add calls.</p>}
      {currencies.length > 1 && <p>Different currencies are never added.</p>}
      {currencies.length === 0 ? (
        <p>No call has a known cost.</p>
      ) : (
        <div className="mt-3 flex flex-wrap gap-4">
          {currencies.map(({ currency, nanos, byBasis }) => (
            <dl
              key={currency}
              aria-label={`Total in ${currency}`}
              className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-1 rounded-md border border-line bg-surface p-4 tabular-nums"
            >
              <dt className="font-medium">{isPartial ? "Known so far" : "Total"}</dt>
              <dd className="text-right font-medium">{formatCost(nanos, currency)}</dd>
              {costBases.map((basis) => {
                const amount = byBasis[basis];
                return (
                  <div key={basis} className="contents text-secondary">
                    <dt>{basisLabels[basis].label}</dt>
                    <dd className="text-right">
                      {amount === null ? "None" : formatCost(amount, currency)}
                    </dd>
                  </div>
                );
              })}
            </dl>
          ))}
        </div>
      )}
    </section>
  );
}
