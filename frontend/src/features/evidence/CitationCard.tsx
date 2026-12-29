import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";

import { useApi } from "../../api/ApiContext";
import { draftQueries } from "../../api/proposed/draftQueries";
import type { DraftsApi } from "../../api/proposed/drafts";
import { QueryView } from "../../shared/QueryView";
import { Badge } from "../../shared/ui/Badge";
import { Button } from "../../shared/ui/Button";
import { Timestamp } from "../../shared/ui/Timestamp";
import { LocatorText } from "./LocatorText";
import { CITATION_PARAM, citationButtonId } from "./selection";

export function CitationCard({ api, evidenceId }: { api: DraftsApi; evidenceId: string }) {
  const { workspaceId } = useApi();
  const [params, setParams] = useSearchParams();
  const query = useQuery(draftQueries.evidence(api, workspaceId, evidenceId));
  return (
    <div className="border-l-2 border-control pl-4">
      {/* A citation that cannot be read must not look like a checked one. */}
      {query.error && (
        <p className="mb-2">
          <Badge tone="warning">Unverified citation</Badge>
        </p>
      )}
      <QueryView query={query} subject="citation">
        {(evidence) => (
          <>
            <p className="font-medium">{evidence.source_title}</p>
            <blockquote className="my-2 break-words">“{evidence.quote}”</blockquote>
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-1 text-secondary [&_dd]:break-words">
              <dt>Place</dt>
              <dd>
                <LocatorText locator={evidence.locator} />
              </dd>
              <dt>Source</dt>
              <dd>
                {evidence.source_id}, version {evidence.source_version}
              </dd>
              <dt>SHA-256</dt>
              <dd>{evidence.source_sha256}</dd>
              <dt>Retrieved</dt>
              <dd>
                <Timestamp value={evidence.retrieved_at} />
              </dd>
            </dl>
            {evidence.locator.kind === "page" && (
              <Button
                id={citationButtonId(evidenceId)}
                className="mt-3"
                aria-pressed={params.get(CITATION_PARAM) === evidenceId}
                onClick={() => {
                  setParams(
                    (current) => {
                      current.set(CITATION_PARAM, evidenceId);
                      return current;
                    },
                    { preventScrollReset: true },
                  );
                }}
              >
                Show in document
              </Button>
            )}
          </>
        )}
      </QueryView>
    </div>
  );
}
