import { Link } from "react-router";

import type { RunSnapshot, RunTask } from "../../api/proposed/runEvents";
import { CASE_PARAM, CASES_PATH } from "../../app/screens";
import { RunStatusBadge } from "../../shared/RunStatusBadge";
import { Badge } from "../../shared/ui/Badge";
import { inlineLink } from "../../shared/ui/inlineLink";
import { Timestamp } from "../../shared/ui/Timestamp";
import { DraftLink } from "../../shared/DraftLink";
import { LongId } from "../../shared/ui/LongId";
import { pollingInterval } from "./runQueries";

const openStatuses: RunTask["status"][] = ["QUEUED", "RUNNING", "RETRYING"];

export function RunSummary({ run }: { run: RunSnapshot }) {
  const ended = run.tasks.filter((task) => !openStatuses.includes(task.status)).length;
  // Once the run has ended, its status says what became of the request.
  const isCancelling = run.cancel_requested && pollingInterval(run.status) !== false;
  return (
    <dl className="mb-4 grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2 [&_dd]:break-words [&_dt]:text-secondary">
      <dt>Status</dt>
      <dd>
        <div role="status" className="flex flex-wrap gap-2">
          <RunStatusBadge status={run.status} />
          {isCancelling && <Badge tone="warning">Cancel requested</Badge>}
        </div>
      </dd>
      <dt>Run</dt>
      <dd>
        <LongId>{run.run_id}</LongId>
      </dd>
      <dt>Case</dt>
      <dd>
        <Link
          to={{
            pathname: CASES_PATH,
            search: new URLSearchParams({ [CASE_PARAM]: run.case_id }).toString(),
          }}
          className={inlineLink}
        >
          <LongId>{run.case_id}</LongId>
        </Link>
      </dd>
      <dt>Draft</dt>
      <dd>
        {run.draft_revision > 0 ? (
          <DraftLink run={run}>Open revision {run.draft_revision}</DraftLink>
        ) : (
          "No draft yet"
        )}
      </dd>
      <dt>Tasks</dt>
      {/* Not a percentage: a run can still add tasks (GAP-44). */}
      <dd>
        {run.tasks.length > 0
          ? `${String(ended)} ended, of ${String(run.tasks.length)} known so far`
          : "None yet"}
      </dd>
      <dt>State at</dt>
      <dd>
        <Timestamp value={run.observed_at} precise />
      </dd>
    </dl>
  );
}
