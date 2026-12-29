import { useQuery } from "@tanstack/react-query";
import { generatePath, Link } from "react-router";

import { useApi } from "../../api/ApiContext";
import { caseQueries } from "../../api/queries";
import { EVIDENCE_PATH } from "../../app/screens";
import { QueryView } from "../../shared/QueryView";
import { Timestamp } from "../../shared/ui/Timestamp";
import { CaseProgress } from "./CaseProgress";
import { StartRun } from "./StartRun";

export function CaseDetails({ caseId }: { caseId: string }) {
  const { cases, worklist, workspaceId } = useApi();
  const query = useQuery(caseQueries.detail(cases, workspaceId, caseId));
  return (
    <QueryView query={query} subject="case">
      {(item) => (
        <div className="flex flex-col items-start gap-4">
          <dl className="grid w-full grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-3 [&_dd]:break-words [&_dt]:text-secondary">
            <dt>Request</dt>
            <dd>{item.service_request_ref}</dd>
            <dt>Policy family</dt>
            <dd>{item.policy_family}</dd>
            <dt>Patient</dt>
            <dd>{item.patient_id}</dd>
            <dt>Tenant</dt>
            <dd>{item.tenant_id}</dd>
            <dt>Created</dt>
            <dd>
              <Timestamp value={item.created_at} />
            </dd>
          </dl>
          {worklist ? (
            <CaseProgress api={worklist} caseId={caseId} />
          ) : (
            <p className="text-secondary">
              The API does not provide the status, requirements or documents of a case yet.
            </p>
          )}
          <StartRun item={item} />
          <Link
            to={generatePath(EVIDENCE_PATH, { caseId: item.case_id })}
            className="inline-flex min-h-11 items-center text-forest underline underline-offset-4"
          >
            Open evidence review
          </Link>
        </div>
      )}
    </QueryView>
  );
}
