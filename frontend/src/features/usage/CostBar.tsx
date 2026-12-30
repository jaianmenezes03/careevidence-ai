import { costBases } from "../../api/proposed/usage";
import { cn } from "../../shared/ui/cn";
import type { ComponentCost, ComponentUsage } from "./costs";
import { basisLabels } from "./labels";

const percent = (share: number) => `${String(share * 100)}%`;

/** A picture only. The same amounts are beside it as text. */
export function CostBar({ parts }: Pick<ComponentCost, "parts">) {
  return (
    <div aria-hidden className="relative my-1 h-3 rounded-[3px] bg-surface-subtle">
      {parts
        .filter((part) => part.nanos > 0)
        .map(({ basis, start, share }) => (
          <span
            key={basis}
            data-testid="cost-bar"
            className={cn("absolute inset-y-0 min-w-0.5 rounded-[3px]", basisLabels[basis].bar)}
            style={{ left: percent(start), width: percent(share) }}
          />
        ))}
    </div>
  );
}

/** What each kind of bar means, only for those in use. */
export function CostLegend({ components }: { components: ComponentUsage[] }) {
  const used = new Set(
    components.flatMap(({ costs }) =>
      costs.flatMap(({ parts }) =>
        parts.filter((part) => part.nanos > 0).map((part) => part.basis),
      ),
    ),
  );
  return (
    <ul aria-hidden className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-secondary">
      {costBases
        .filter((basis) => used.has(basis))
        .map((basis) => (
          <li key={basis} className="flex items-center gap-2">
            <span className={cn("h-3 w-6 rounded-[3px]", basisLabels[basis].bar)} />
            {basisLabels[basis].label}
          </li>
        ))}
    </ul>
  );
}
