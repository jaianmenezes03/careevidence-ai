import { queryOptions, useQuery } from "@tanstack/react-query";

import { useApi } from "../../api/ApiContext";
import type { EvidenceGraphApi } from "../../api/proposed/evidenceGraph";
import { DraftLink } from "../../shared/DraftLink";
import { QueryView } from "../../shared/QueryView";
import { LongId } from "../../shared/ui/LongId";
import { Timestamp } from "../../shared/ui/Timestamp";
import { useDocumentTitle } from "../../shared/useDocumentTitle";
import { MapExplorer } from "./MapExplorer";

interface EvidenceMapProps {
  api: EvidenceGraphApi;
  title: string;
  caseId: string;
  runId: string;
}

const graphQuery = (api: EvidenceGraphApi, workspaceId: string, caseId: string, runId: string) =>
  queryOptions({
    queryKey: [workspaceId, "evidence-graph", caseId, runId] as const,
    queryFn: ({ signal }) => api.get(caseId, runId, signal),
  });

export function EvidenceMap({ api, title, caseId, runId }: EvidenceMapProps) {
  useDocumentTitle(title);
  const { workspaceId } = useApi();
  const query = useQuery(graphQuery(api, workspaceId, caseId, runId));
  return (
    <div>
      <h1 className="mb-2">{title}</h1>
      <p className="mb-4 text-secondary">
        Illustrative links between a request, its requirements, their citations and the sources. The
        API does not provide them yet.
      </p>
      <QueryView query={query} subject="evidence map">
        {(graph) => (
          <>
            <dl className="mb-6 grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2 [&_dd]:break-all [&_dt]:text-secondary">
              <dt>Case</dt>
              <dd>
                <LongId>{graph.case_id}</LongId>
              </dd>
              <dt>Run</dt>
              <dd>
                <LongId>{graph.run_id}</LongId>
              </dd>
              <dt>Draft</dt>
              <dd>
                <DraftLink run={graph}>Open revision {graph.draft_revision}</DraftLink>
              </dd>
              <dt>Records as of</dt>
              <dd>
                <Timestamp value={graph.as_of} />
              </dd>
            </dl>
            <MapExplorer graph={graph} />
          </>
        )}
      </QueryView>
    </div>
  );
}
