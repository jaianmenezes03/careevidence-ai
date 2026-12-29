import type { CorrectionReason, ReviewDecision, ReviewRequest } from "../../api/proposed/drafts";

export const correctionReasons: Record<CorrectionReason, string> = {
  WRONG_STATUS: "The status is wrong",
  WRONG_CITATION: "The citation is wrong",
  SOURCE_NOT_CONSIDERED: "A source was not considered",
  WRONG_SUMMARY: "The summary is wrong",
};

export interface CorrectionInput {
  /** Only for the list on screen. */
  key: string;
  requirementId: string;
  reason: CorrectionReason | "";
  note: string;
}

/** What the person wrote and did not send yet. */
export interface ReviewInput {
  corrections: CorrectionInput[];
  rejectionReason: string;
}

export const newCorrection = (): CorrectionInput => ({
  key: crypto.randomUUID(),
  requirementId: "",
  reason: "",
  note: "",
});

export const emptyInput = (): ReviewInput => ({
  corrections: [newCorrection()],
  rejectionReason: "",
});

export function toRequest(
  decision: ReviewDecision,
  revision: number,
  input: ReviewInput,
): ReviewRequest {
  const base = { expected_draft_revision: revision };
  switch (decision) {
    case "ACCEPT_DRAFT":
      return { ...base, decision };
    case "REQUEST_CORRECTION":
      return {
        ...base,
        decision,
        corrections: input.corrections.flatMap(({ requirementId, reason, note }) =>
          // The form does not send without a reason; this only tells the compiler.
          reason ? [{ requirement_id: requirementId, reason, note: note.trim() }] : [],
        ),
      };
    case "REJECT_DRAFT":
      return { ...base, decision, reason: input.rejectionReason.trim() };
  }
}
