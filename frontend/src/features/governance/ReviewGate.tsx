import { useQuery } from "@tanstack/react-query";

import { useApi } from "../../api/ApiContext";
import { errorKind } from "../../api/errors";
import { draftQueries } from "../../api/proposed/draftQueries";
import type { Draft, DraftsApi } from "../../api/proposed/drafts";
import { DraftLink } from "../../shared/DraftLink";
import { QueryView } from "../../shared/QueryView";
import { countByStatus } from "../../shared/requirementCounts";
import { requirementStatuses } from "../../shared/requirementStatuses";
import { ReviewBlockers } from "../../shared/ReviewBlockers";
import { ReviewOutcome } from "../../shared/ReviewOutcome";
import { RunStatusBadge } from "../../shared/RunStatusBadge";
import { Badge } from "../../shared/ui/Badge";

interface ReviewGateProps {
  api: DraftsApi;
  caseId: string;
  runId: string;
}

/** Only the state. The decision is taken in the evidence review, beside the sources. */
export function ReviewGate({ api, caseId, runId }: ReviewGateProps) {
  const { workspaceId } = useApi();
  const query = useQuery(draftQueries.draft(api, workspaceId, caseId, runId));
  // A draft that was on screen and is gone means that the access ended, which QueryView says.
  const hasNoDraft =
    query.error && query.data === undefined && errorKind(query.error) === "not-found";
  return (
    <section aria-labelledby="review-gate" className="mt-8">
      <h2 id="review-gate">Review gate</h2>
      <p className="mb-3 text-secondary">
        A person has to review every draft. The decision is taken in the evidence review, where each
        source can be read.
      </p>
      {hasNoDraft ? (
        <p>There is no draft to review. The run has none yet, or you may not read it.</p>
      ) : (
        <QueryView query={query} subject="draft">
          {(draft) => <GateState draft={draft} />}
        </QueryView>
      )}
    </section>
  );
}

function GateState({ draft }: { draft: Draft }) {
  const { status, draft_revision: revision, requirements, review } = draft;
  const canAccept = review.allowed_decisions.includes("ACCEPT_DRAFT");
  return (
    <div className="flex flex-col items-start gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <span className="font-medium">Revision {revision}</span>
        <RunStatusBadge status={status} />
        <span className="text-secondary">{countByStatus(requirements)}</span>
      </div>
      <ul aria-label="Requirements of the draft" className="w-full max-w-xl border-t border-line">
        {requirements.map(({ requirement_id: id, status: requirementStatus }) => {
          const { label, tone } = requirementStatuses[requirementStatus];
          return (
            <li
              key={id}
              className="flex flex-wrap items-center justify-between gap-x-3 border-b border-line py-1"
            >
              <span className="min-w-0 wrap-anywhere">
                <DraftLink run={draft} requirementId={id}>
                  {id}
                </DraftLink>
              </span>
              <Badge tone={tone}>{label}</Badge>
            </li>
          );
        })}
      </ul>
      {status === "AWAITING_REVIEW" && (
        <div>
          <ReviewBlockers review={review} />
          {canAccept && review.blockers.length === 0 && (
            <p>Nothing blocks this draft. It still waits for the decision of a person.</p>
          )}
        </div>
      )}
      <ReviewOutcome draft={draft} />
      {(status === "CANCELLED" || status === "FAILED") && (
        <p>The run ended without a review, so nobody can review this draft.</p>
      )}
      <DraftLink run={draft}>Open the evidence review</DraftLink>
      {status !== "FINALIZED" && (
        <p className="text-secondary">
          A review is about the documentation only. It is not a clinical or payer approval.
        </p>
      )}
    </div>
  );
}
