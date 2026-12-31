import { useQuery } from "@tanstack/react-query";
import { generatePath, Link } from "react-router";

import { useApi } from "../../api/ApiContext";
import type { PermissionsApi, RunPermissions } from "../../api/proposed/permissions";
import { RUN_PATH } from "../../app/screens";
import { QueryView } from "../../shared/QueryView";
import { inlineLink } from "../../shared/ui/inlineLink";
import { LongId } from "../../shared/ui/LongId";
import { Timestamp } from "../../shared/ui/Timestamp";
import { useDocumentTitle } from "../../shared/useDocumentTitle";
import { ActionList } from "./ActionList";
import { describeCode } from "./labels";
import { ReviewGate } from "./ReviewGate";
import { RunAudit } from "./RunAudit";
import { ToolTable } from "./ToolTable";

interface RunPermissionsViewProps {
  api: PermissionsApi;
  title: string;
  runId: string;
}

export function RunPermissionsView({ api, title, runId }: RunPermissionsViewProps) {
  useDocumentTitle(title);
  const { workspaceId } = useApi();
  const query = useQuery({
    queryKey: [workspaceId, "run-permissions", runId],
    queryFn: ({ signal }) => api.get(runId, signal),
  });
  return (
    <div>
      <h1 className="mb-2">{title}</h1>
      <p className="mb-4 text-secondary">
        Illustrative permissions of one run. The API does not provide them yet.
      </p>
      <QueryView query={query} subject="permissions of the run">
        {(permissions) => <Permissions permissions={permissions} />}
      </QueryView>
    </div>
  );
}

function Permissions({ permissions }: { permissions: RunPermissions }) {
  const { audit, drafts } = useApi();
  const { run_id, case_id, roles, observed_at, tools, human_only, always_blocked } = permissions;
  return (
    <>
      <dl className="mb-4 grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2 [&_dd]:break-words [&_dt]:text-secondary">
        <dt>Run</dt>
        <dd>
          <Link to={generatePath(RUN_PATH, { runId: run_id })} className={inlineLink}>
            <LongId>{run_id}</LongId>
          </Link>
        </dd>
        <dt>Case</dt>
        <dd>
          <LongId>{case_id}</LongId>
        </dd>
        <dt>Your role</dt>
        <dd>{roles.map(describeCode).join(", ") || "None"}</dd>
        <dt>State at</dt>
        <dd>
          <Timestamp value={observed_at} precise />
        </dd>
      </dl>
      <p className="mb-6">
        This page only shows permissions. The server checks them again on every call, and nothing
        here changes them.
      </p>
      <ToolTable tools={tools} />
      <div className="grid gap-8 desktop:grid-cols-2">
        <ActionList
          id="human-only"
          title="Only a person"
          description="A run never does this. The draft says what you may decide now."
          codes={human_only}
        />
        <ActionList
          id="always-blocked"
          title="Always blocked"
          description="No role and no setting can allow this."
          codes={always_blocked}
        />
      </div>
      {drafts && <ReviewGate api={drafts} caseId={case_id} runId={run_id} />}
      {audit && <RunAudit api={audit} runId={run_id} />}
    </>
  );
}
