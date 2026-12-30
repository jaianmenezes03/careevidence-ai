import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { useApi } from "../../api/ApiContext";
import type { Evidence } from "../../api/proposed/recordEvidence";
import { evidenceQueries } from "../../api/queries";
import { QueryView } from "../../shared/QueryView";
import { Badge } from "../../shared/ui/Badge";

interface CitationViewProps {
  evidenceId: string;
  /** The run it was opened from, or null outside a run. */
  runId: string | null;
  children: (evidence: Evidence) => ReactNode;
}

/** Reads one citation. One that cannot be read must not look like a checked one. */
export function CitationView({ evidenceId, runId, children }: CitationViewProps) {
  const { evidence, workspaceId } = useApi();
  const query = useQuery(evidenceQueries.detail(evidence, workspaceId, evidenceId, runId));
  return (
    <>
      {query.error && (
        <p className="mb-2">
          <Badge tone="warning">Unverified citation</Badge>
        </p>
      )}
      <QueryView query={query} subject="citation">
        {children}
      </QueryView>
    </>
  );
}
