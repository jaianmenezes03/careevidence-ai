import { Link, useSearchParams } from "react-router";

import type { Queue, Worklist } from "../../api/proposed/worklist";
import { QUEUE_PARAM, queueLabels, queues, withParam } from "./filters";

interface QueueNavigationProps {
  current: Queue | undefined;
  /** Left out while unknown, so no count is ever made up. */
  totals: Worklist["totals"] | undefined;
}

export function QueueNavigation({ current, totals }: QueueNavigationProps) {
  const [params] = useSearchParams();
  const entries = [
    { queue: undefined, label: "All cases", total: totals?.all },
    ...queues.map((queue) => ({ queue, label: queueLabels[queue], total: totals?.[queue] })),
  ];
  return (
    <nav aria-label="Queues">
      <ul className="flex flex-wrap gap-1">
        {entries.map(({ queue, label, total }) => (
          <li key={label}>
            <Link
              to={{ search: withParam(params, QUEUE_PARAM, queue).toString() }}
              preventScrollReset
              {...(queue === current && { "aria-current": "true" as const })}
              className="inline-flex min-h-9 items-center gap-2 rounded-sm px-3 text-secondary hover:bg-surface-subtle hover:text-ink aria-[current]:bg-sage aria-[current]:font-semibold aria-[current]:text-ink pointer-coarse:min-h-11"
            >
              {label} <span className="tabular-nums">{total}</span>
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
