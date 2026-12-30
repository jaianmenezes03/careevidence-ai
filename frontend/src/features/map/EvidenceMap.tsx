import { queryOptions, useQuery } from "@tanstack/react-query";

import { useApi } from "../../api/ApiContext";
import type { EvidenceGraphApi } from "../../api/evidenceGraph";
import { DraftLink } from "../../shared/DraftLink";
import { QueryView } from "../../shared/QueryView";
import { Timestamp } from "../../shared/ui/Timestamp";
import { useDocumentTitle } from "../../shared/useDocumentTitle";
import { MapExplorer } from "./MapExplorer";

interface EvidenceMapProps {
  title: string;
  caseId: string;
  runId: string;
}

const graphQuery = (api: EvidenceGraphApi, workspaceId: string, caseId: string, runId: string) =>
  queryOptions({
    queryKey: [workspaceId, "evidence-graph", caseId, runId] as const,
    queryFn: ({ signal }) => api.get(caseId, runId, signal),
  });

export function EvidenceMap({ title, caseId, runId }: EvidenceMapProps) {
  useDocumentTitle(title);
  const { evidenceGraph, workspaceId } = useApi();
  const query = useQuery(graphQuery(evidenceGraph, workspaceId, caseId, runId));
  return (
    <div>
      <h1 className="mb-2">{title}</h1>
      <p className="mb-4 text-secondary">
        How a request, its requirements, their citations and the records are linked.
      </p>
      <QueryView query={query} subject="evidence map">
        {(graph) => (
          <>
            <dl className="mb-6 grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2 [&_dd]:break-all [&_dt]:text-secondary">
              <dt>Case</dt>
              <dd>{graph.case_id}</dd>
              <dt>Run</dt>
              <dd>{graph.run_id}</dd>
              <dt>Draft</dt>
              <dd>
                {graph.draft_revision > 0 ? (
                  <DraftLink run={graph}>Open revision {graph.draft_revision}</DraftLink>
                ) : (
                  "No draft yet"
                )}
              </dd>
              <dt>Records as of</dt>
              <dd>
                <Timestamp value={graph.as_of} />
              </dd>
            </dl>
            {graph.draft_revision === 0 && (
              <p className="mb-6">
                The map has only the records and the links that they state. The requirements and
                their citations come with the draft, so nothing here says that one is missing.
              </p>
            )}
            <MapExplorer graph={graph} />
          </>
        )}
      </QueryView>
    </div>
  );
}
