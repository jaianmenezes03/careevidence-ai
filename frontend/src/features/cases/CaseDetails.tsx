import { useQuery } from "@tanstack/react-query";

import { useApi } from "../../api/ApiContext";
import { caseQueries } from "../../api/queries";
import { QueryView } from "../../shared/QueryView";
import { Timestamp } from "../../shared/ui/Timestamp";
import { CaseProgress } from "./CaseProgress";
import { StartRun } from "./StartRun";

export function CaseDetails({ caseId }: { caseId: string }) {
  const { cases, workspaceId } = useApi();
  const query = useQuery(caseQueries.detail(cases, workspaceId, caseId));
  return (
    <QueryView query={query} subject="case">
      {(item) => (
        <div className="flex flex-col items-start gap-4">
          <dl className="grid w-full grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-3 [&_dd]:break-words [&_dt]:text-secondary">
            <dt>Request</dt>
            <dd>
              {item.request_title}
              <span className={item.request_title ? "block text-secondary" : undefined}>
                {item.service_request_ref}
              </span>
            </dd>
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
          <CaseProgress item={item} />
          <StartRun item={item} />
        </div>
      )}
    </QueryView>
  );
}
