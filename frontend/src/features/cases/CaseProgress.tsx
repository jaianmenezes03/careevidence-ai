import { useQuery } from "@tanstack/react-query";

import { useApi } from "../../api/ApiContext";
import type { WorklistApi } from "../../api/proposed/worklist";
import { worklistQueries } from "../../api/proposed/worklistQueries";
import { QueryView } from "../../shared/QueryView";
import { RunStatusBadge } from "../../shared/RunStatusBadge";
import { Timestamp } from "../../shared/ui/Timestamp";
import { RequirementSummary } from "./RequirementSummary";
import { ReviewLink } from "./ReviewLink";
import { RunLink } from "./RunLink";

export function CaseProgress({ api, caseId }: { api: WorklistApi; caseId: string }) {
  const { workspaceId } = useApi();
  const query = useQuery(worklistQueries.detail(api, workspaceId, caseId));
  return (
    <section aria-labelledby="case-progress" className="w-full">
      <h3 id="case-progress" className="mb-3">
        Progress
      </h3>
      <QueryView query={query} subject="progress of the case">
        {(item) => (
          <>
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-3 [&_dt]:text-secondary">
              <dt>Latest run</dt>
              <dd className="flex flex-col items-start">
                <RunStatusBadge status={item.run_status} />
                {item.latest_run_id && <RunLink runId={item.latest_run_id} />}
              </dd>
              <dt>Requirements</dt>
              <dd>
                <RequirementSummary counts={item.requirements} />
              </dd>
              <dt>Documents</dt>
              <dd>{item.document_count}</dd>
              <dt>Updated</dt>
              <dd>
                <Timestamp value={item.updated_at} />
              </dd>
            </dl>
            {item.draft_run_id ? (
              <ReviewLink caseId={caseId} runId={item.draft_run_id} />
            ) : (
              <p className="mt-3 text-secondary">No draft to review yet.</p>
            )}
          </>
        )}
      </QueryView>
    </section>
  );
}
