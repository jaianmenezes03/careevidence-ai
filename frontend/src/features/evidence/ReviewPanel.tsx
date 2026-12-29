import { type ReactNode, useRef } from "react";

import type { Draft, DraftsApi, ReviewDecision } from "../../api/proposed/drafts";
import { RunStatusBadge } from "../../shared/RunStatusBadge";
import { Button } from "../../shared/ui/Button";
import { Timestamp } from "../../shared/ui/Timestamp";
import { ExportDraft } from "./ExportDraft";
import { ReviewDialog } from "./ReviewDialog";
import { ReviewFailure } from "./ReviewFailure";
import type { Review } from "./useReview";

const recordedLabels: Record<ReviewDecision, string> = {
  ACCEPT_DRAFT: "Marked as reviewed",
  REQUEST_CORRECTION: "Correction requested",
  REJECT_DRAFT: "Draft rejected",
};

interface ReviewPanelProps {
  api: DraftsApi;
  draft: Draft;
  review: Review;
}

/** What a person can decide about the draft. The server says what is allowed and why not. */
export function ReviewPanel({ api, draft, review }: ReviewPanelProps) {
  const heading = useRef<HTMLHeadingElement>(null);
  const { status, draft_revision: revision } = draft;
  const { recorded } = review;
  return (
    <section aria-labelledby="review" className="mt-8 flex flex-col items-start gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 id="review" ref={heading} tabIndex={-1}>
          Review
        </h2>
        <RunStatusBadge status={status} />
      </div>
      {recorded && (
        <p role="status">
          {recordedLabels[recorded.decision]}, revision {recorded.draft_revision},{" "}
          <Timestamp value={recorded.reviewed_at} />
        </p>
      )}
      {status === "AWAITING_REVIEW" && !recorded && <Decisions draft={draft} review={review} />}
      {(status === "QUEUED" || status === "RUNNING") && (
        <p>A new revision is being prepared. This page looks for it every few seconds.</p>
      )}
      {status === "FINALIZED" && (
        <p>
          A person reviewed revision {revision} of this documentation draft. This is not a clinical
          or payer approval.
        </p>
      )}
      {status === "REJECTED" && <p>This draft was rejected. It cannot be reviewed again.</p>}
      {draft.review.can_export && <ExportDraft api={api} draft={draft} />}
      <ReviewDialog
        draft={draft}
        review={review}
        onClosed={(opener) => {
          // After a decision, the button that opened the dialog is gone.
          (opener?.isConnected ? opener : heading.current)?.focus();
        }}
      />
    </section>
  );
}

function Decisions({ draft, review }: { draft: Draft; review: Review }) {
  const { allowed_decisions: allowed, blockers } = draft.review;
  const { readRevision, error, isPending, open } = review;
  const revision = draft.draft_revision;
  if (readRevision !== undefined && readRevision !== revision) {
    return (
      <div role="status" className="flex flex-col items-start gap-3">
        <p>
          Revision {revision} replaced revision {readRevision}. Read it before you decide. What you
          wrote is kept.
        </p>
        <Button onClick={review.confirmRead}>I have read revision {revision}</Button>
      </div>
    );
  }

  const decide = (decision: ReviewDecision, label: ReactNode, primary = false) => {
    const blocked = !allowed.includes(decision);
    return (
      <Button
        variant={primary ? "primary" : "secondary"}
        // Not "disabled", so the keyboard reaches the button and hears the reason.
        aria-disabled={blocked || isPending}
        {...(blocked && { "aria-describedby": "review-blocked" })}
        onClick={() => {
          if (!blocked && !isPending) review.openDialog(decision);
        }}
      >
        {label}
      </Button>
    );
  };

  return (
    <>
      <div id="review-blocked" className="empty:hidden">
        {blockers.length > 0 ? (
          <>
            <p>This draft cannot be marked as reviewed yet:</p>
            <ul className="mt-2 list-disc pl-5">
              {blockers.map(({ requirement_id: id, reason }) => (
                <li key={`${id ?? ""}: ${reason}`} className="break-words">
                  {id && `${id}: `}
                  {reason}
                </li>
              ))}
            </ul>
          </>
        ) : (
          !allowed.includes("ACCEPT_DRAFT") && (
            <p>With your current access, you cannot mark this draft as reviewed.</p>
          )
        )}
      </div>
      <div className="flex flex-wrap gap-3">
        {decide("ACCEPT_DRAFT", "Mark draft as reviewed", true)}
        {allowed.includes("REQUEST_CORRECTION") &&
          decide("REQUEST_CORRECTION", "Request correction")}
        {allowed.includes("REJECT_DRAFT") && decide("REJECT_DRAFT", "Reject draft")}
      </div>
      {isPending && !open && <p role="status">Recording your decision…</p>}
      {error && !open && <ReviewFailure error={error} />}
      <p className="text-secondary">
        A review is about the documentation only. It is not a clinical or payer approval, and
        nothing is sent to anyone.
      </p>
    </>
  );
}
