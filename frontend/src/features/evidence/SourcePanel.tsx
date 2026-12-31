import { useQuery } from "@tanstack/react-query";

import { useApi } from "../../api/ApiContext";
import { evidenceQueries } from "../../api/queries";
import { QueryView } from "../../shared/QueryView";
import { EvidenceSource } from "./EvidenceSource";

/** The source of the selected citation. */
export function SourcePanel({ evidenceId, runId }: { evidenceId: string; runId: string }) {
  const { evidence: api, workspaceId } = useApi();
  const query = useQuery(evidenceQueries.detail(api, workspaceId, evidenceId, runId));
  return (
    <QueryView query={query} subject="citation">
      {(evidence) => <EvidenceSource evidence={evidence} runId={runId} />}
    </QueryView>
  );
}
