import { type ReactNode, useId, useRef } from "react";

import { errorKind } from "../../api/errors";
import type { Draft, ReviewDecision } from "../../api/proposed/drafts";
import { isDenied } from "../../shared/QueryView";
import { Button } from "../../shared/ui/Button";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { LongId } from "../../shared/ui/LongId";
import { CorrectionFields } from "./CorrectionFields";
import { NoteField } from "./NoteField";
import { ReviewFailure } from "./ReviewFailure";
import type { Review } from "./useReview";

const texts: Record<ReviewDecision, { title: string; description: string; action: string }> = {
  ACCEPT_DRAFT: {
    title: "Mark this draft as reviewed?",
    description:
      "It records that you reviewed this administrative documentation draft. It is not a clinical or payer approval.",
    action: "Mark as reviewed",
  },
  REQUEST_CORRECTION: {
    title: "Request a correction?",
    description: "The draft is prepared again, as a new revision that needs its own review.",
    action: "Request correction",
  },
  REJECT_DRAFT: {
    title: "Reject this draft?",
    description: "It closes the run without a reviewed draft.",
    action: "Reject draft",
  },
};

interface ReviewDialogProps {
  draft: Draft;
  review: Review;
  /** Receives the element that had the focus when the dialog opened. */
  onClosed: (opener: HTMLElement | null) => void;
}

export function ReviewDialog({ draft, review, onClosed }: ReviewDialogProps) {
  const { open, input, setInput, readRevision, error, isPending } = review;
  const formId = useId();
  const opener = useRef<HTMLElement>(null);
  const kind = error ? errorKind(error) : undefined;
  // Only after a refusal that the same form cannot fix.
  const over = kind !== undefined && (isDenied(kind) || kind === "conflict");
  const text = texts[open ?? "ACCEPT_DRAFT"];

  const fields: Record<ReviewDecision, ReactNode> = {
    ACCEPT_DRAFT: null,
    REQUEST_CORRECTION: (
      <CorrectionFields
        requirementIds={draft.requirements.map((item) => item.requirement_id)}
        corrections={input.corrections}
        onChange={(corrections) => {
          setInput((current) => ({ ...current, corrections }));
        }}
      />
    ),
    REJECT_DRAFT: (
      <NoteField
        label="Reason"
        required
        value={input.rejectionReason}
        onChange={(rejectionReason) => {
          setInput((current) => ({ ...current, rejectionReason }));
        }}
      />
    ),
  };

  return (
    <ConfirmDialog
      open={Boolean(open)}
      onClose={review.closeDialog}
      onOpenAutoFocus={() => {
        opener.current = document.activeElement as HTMLElement | null;
      }}
      onCloseAutoFocus={(event) => {
        event.preventDefault();
        onClosed(opener.current);
      }}
      title={text.title}
      description={text.description}
      closeLabel={isPending || error ? "Close" : "Cancel"}
      action={
        !over && (
          <Button type="submit" form={formId} variant="primary" aria-disabled={isPending}>
            {isPending ? "Recording…" : error ? "Try again" : text.action}
          </Button>
        )
      }
    >
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2 [&_dd]:break-all [&_dt]:text-secondary">
        <dt>Case</dt>
        <dd>
          <LongId>{draft.case_id}</LongId>
        </dd>
        <dt>Run</dt>
        <dd>
          <LongId>{draft.run_id}</LongId>
        </dd>
        <dt>Draft revision</dt>
        <dd>{readRevision}</dd>
      </dl>
      {!over && (
        <form
          id={formId}
          onSubmit={(event) => {
            event.preventDefault();
            review.send();
          }}
        >
          <fieldset disabled={isPending} className="flex min-w-0 flex-col gap-4">
            {open && fields[open]}
          </fieldset>
        </form>
      )}
      {error && <ReviewFailure error={error} />}
    </ConfirmDialog>
  );
}
