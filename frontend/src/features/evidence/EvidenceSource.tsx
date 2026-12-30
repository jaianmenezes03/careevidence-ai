import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense } from "react";

import { useApi } from "../../api/ApiContext";
import type { PageLocator } from "../../api/evidence";
import type { Evidence } from "../../api/proposed/recordEvidence";
import { evidenceQueries } from "../../api/queries";
import { QueryView } from "../../shared/QueryView";
import { sourceName } from "./sourceName";

const DocumentViewer = lazy(() => import("./DocumentViewer"));

interface EvidenceSourceProps {
  evidence: Evidence;
  /** The run it was opened from, or null outside a run. */
  runId: string | null;
}

function PageSource({ evidence, runId, locator }: EvidenceSourceProps & { locator: PageLocator }) {
  const { evidence: api, workspaceId } = useApi();
  const { source_id: documentId, source_version: version } = evidence;
  const title = sourceName(evidence);
  const query = useQuery(evidenceQueries.content(api, workspaceId, documentId, version, runId));
  return (
    <>
      <p className="mb-3 break-words text-secondary">
        {title}, version {version}
      </p>
      <QueryView query={query} subject="document">
        {(data) => (
          <Suspense fallback={<p role="status">Opening the document…</p>}>
            <DocumentViewer key={evidence.evidence_id} data={data} title={title} cited={locator} />
          </Suspense>
        )}
      </QueryView>
    </>
  );
}

/** The document of a citation, open at the cited place. */
export function EvidenceSource({ evidence, runId }: EvidenceSourceProps) {
  return evidence.locator.kind === "page" ? (
    <PageSource evidence={evidence} runId={runId} locator={evidence.locator} />
  ) : (
    <p>This source is a record, not a document. The citation shows its exact value.</p>
  );
}
