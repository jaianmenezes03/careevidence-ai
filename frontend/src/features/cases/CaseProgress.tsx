import { Link } from "react-router";

import type { Case } from "../../api/cases";
import { PERMISSIONS_PATH, RUN_PARAM } from "../../app/screens";
import { MapLink } from "../../shared/MapLink";
import { RunStatusBadge } from "../../shared/RunStatusBadge";
import { inlineLink } from "../../shared/ui/inlineLink";
import { Timestamp } from "../../shared/ui/Timestamp";
import { RequirementSummary } from "./RequirementSummary";
import { ReviewLink } from "./ReviewLink";
import { RunLink } from "./RunLink";

export function CaseProgress({ item }: { item: Case }) {
  return (
    <section aria-labelledby="case-progress" className="w-full">
      <h3 id="case-progress" className="mb-3">
        Progress
      </h3>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-3 [&_dt]:text-secondary">
        <dt>Latest run</dt>
        <dd className="flex flex-col items-start">
          <RunStatusBadge status={item.run_status} />
          {item.latest_run_id && (
            <>
              <RunLink runId={item.latest_run_id} />
              <MapLink caseId={item.case_id} runId={item.latest_run_id} />
              <Link
                to={{
                  pathname: PERMISSIONS_PATH,
                  search: new URLSearchParams({ [RUN_PARAM]: item.latest_run_id }).toString(),
                }}
                className={inlineLink}
              >
                Open permissions and audit
              </Link>
            </>
          )}
        </dd>
        <dt>Requirements</dt>
        <dd>
          <RequirementSummary counts={item.requirements} />
        </dd>
        <dt>Patient documents</dt>
        <dd>{item.document_count}</dd>
        <dt>Updated</dt>
        <dd>
          <Timestamp value={item.updated_at} />
        </dd>
      </dl>
      {item.draft_run_id ? (
        <ReviewLink caseId={item.case_id} runId={item.draft_run_id} />
      ) : (
        <p className="mt-3 text-secondary">No draft to review yet.</p>
      )}
    </section>
  );
}
