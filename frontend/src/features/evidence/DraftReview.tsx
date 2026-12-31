import { useQuery } from "@tanstack/react-query";
import { generatePath, Link } from "react-router";

import { useApi } from "../../api/ApiContext";
import { draftQueries } from "../../api/proposed/draftQueries";
import type { DraftsApi } from "../../api/proposed/drafts";
import { MAP_PATH, RUN_PARAM } from "../../app/screens";
import { QueryView } from "../../shared/QueryView";
import { inlineLink } from "../../shared/ui/inlineLink";
import { useDocumentTitle } from "../../shared/useDocumentTitle";
import { RequirementChecklist } from "./RequirementChecklist";
import { ReviewPanel } from "./ReviewPanel";
import { countByStatus } from "../../shared/requirementCounts";
import { LongId } from "../../shared/ui/LongId";
import { SourceArea } from "./SourceArea";
import { useReview } from "./useReview";

interface DraftReviewProps {
  api: DraftsApi;
  title: string;
  caseId: string;
  runId: string;
}

export function DraftReview({ api, title, caseId, runId }: DraftReviewProps) {
  useDocumentTitle(title);
  const { workspaceId, evidenceGraph } = useApi();
  const query = useQuery(draftQueries.draft(api, workspaceId, caseId, runId));
  // Kept here, above the draft, so a failed update does not erase what the person wrote.
  const review = useReview(api, caseId, runId, query.data);
  return (
    <div>
      <h1 className="mb-2">{title}</h1>
      <p className="mb-4 text-secondary">
        Illustrative draft and citations. The API does not provide them yet.
      </p>
      <QueryView query={query} subject="draft">
        {(draft) => (
          <>
            <dl className="mb-4 grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2 [&_dd]:break-all [&_dt]:text-secondary">
              <dt>Case</dt>
              <dd>
                <LongId>{draft.case_id}</LongId>
              </dd>
              <dt>Run</dt>
              <dd>
                <LongId>{draft.run_id}</LongId>
              </dd>
              <dt>Draft revision</dt>
              <dd>{draft.draft_revision}</dd>
              {evidenceGraph && (
                <>
                  <dt>Links</dt>
                  <dd>
                    <Link
                      to={{
                        pathname: generatePath(MAP_PATH, { caseId }),
                        search: new URLSearchParams({ [RUN_PARAM]: runId }).toString(),
                      }}
                      className={inlineLink}
                    >
                      Open evidence map
                    </Link>
                  </dd>
                </>
              )}
            </dl>
            {draft.warnings.map((warning) => (
              <p key={warning} className="mb-4">
                {warning}
              </p>
            ))}
            <div className="grid gap-8 desktop:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
              <div className="min-w-0">
                <h2 id="requirements">Requirements</h2>
                <p className="mb-3 text-secondary">{countByStatus(draft.requirements)}</p>
                <RequirementChecklist requirements={draft.requirements} />
                <ReviewPanel api={api} draft={draft} review={review} />
              </div>
              <SourceArea requirements={draft.requirements} />
            </div>
          </>
        )}
      </QueryView>
    </div>
  );
}
