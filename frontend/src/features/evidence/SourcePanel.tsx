import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense } from "react";

import { useApi } from "../../api/ApiContext";
import { draftQueries } from "../../api/proposed/draftQueries";
import type { DraftsApi, Evidence, PageLocator } from "../../api/proposed/drafts";
import { QueryView } from "../../shared/QueryView";

const DocumentViewer = lazy(() => import("./DocumentViewer"));

interface PageSourceProps {
  api: DraftsApi;
  evidence: Evidence;
  locator: PageLocator;
}

function PageSource({ api, evidence, locator }: PageSourceProps) {
  const { workspaceId } = useApi();
  const { source_id: documentId, source_version: version, source_title: title } = evidence;
  const query = useQuery(draftQueries.content(api, workspaceId, documentId, version));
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

/** The source of the selected citation. */
export function SourcePanel({ api, evidenceId }: { api: DraftsApi; evidenceId: string }) {
  const { workspaceId } = useApi();
  const query = useQuery(draftQueries.evidence(api, workspaceId, evidenceId));
  return (
    <QueryView query={query} subject="citation">
      {(evidence) =>
        evidence.locator.kind === "page" ? (
          <PageSource api={api} evidence={evidence} locator={evidence.locator} />
        ) : (
          <p>This source is a record, not a document. The citation shows its exact value.</p>
        )
      }
    </QueryView>
  );
}
