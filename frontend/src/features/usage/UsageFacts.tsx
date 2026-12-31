import { generatePath, Link } from "react-router";

import type { RunUsage } from "../../api/proposed/usage";
import { RUN_PATH } from "../../app/screens";
import { RunStatusBadge } from "../../shared/RunStatusBadge";
import { inlineLink } from "../../shared/ui/inlineLink";
import { LongId } from "../../shared/ui/LongId";
import { Timestamp } from "../../shared/ui/Timestamp";
import { countCalls, type CostSummary } from "./costs";

interface UsageFactsProps {
  usage: RunUsage;
  summary: CostSummary;
}

/** Which run it is, and how much of its cost is known. */
export function UsageFacts({ usage, summary: { calls, repeated } }: UsageFactsProps) {
  return (
    <dl className="mb-6 grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2 [&_dd]:break-words [&_dt]:text-secondary">
      <dt>Run</dt>
      <dd>
        <Link to={generatePath(RUN_PATH, { runId: usage.run_id })} className={inlineLink}>
          <LongId>{usage.run_id}</LongId>
        </Link>
      </dd>
      <dt>Status</dt>
      <dd>
        <RunStatusBadge status={usage.run_status} />
      </dd>
      <dt>Calls</dt>
      <dd>
        {calls.length === 0
          ? "None recorded"
          : `${countCalls(calls.length)}, ${String(calls.length - usage.unknown_calls)} with a known cost`}
        {repeated > 0 && (
          <p className="text-secondary">
            {repeated === 1
              ? "1 record arrived again and was not counted"
              : `${String(repeated)} records arrived again and were not counted`}
          </p>
        )}
      </dd>
      <dt>Price list</dt>
      <dd>{usage.pricing_version ?? "None"}</dd>
      <dt>State at</dt>
      <dd>
        <Timestamp value={usage.observed_at} precise />
      </dd>
    </dl>
  );
}
