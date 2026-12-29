import { http, HttpResponse } from "msw";

import type { Draft, ReviewRequest, ReviewResult } from "../api/proposed/drafts";
import type { Evidence } from "../api/proposed/recordEvidence";
import { problem } from "./handlers";

interface Entry {
  draft: Draft;
  /** Becomes the draft after it is read once more, as if a worker had prepared it. */
  next?: Draft;
  reviewedAt?: string;
}

const closed: Draft["review"] = { allowed_decisions: [], blockers: [], can_export: false };

function decide({ draft }: Entry, request: ReviewRequest, reviewedAt: string): Entry {
  switch (request.decision) {
    case "ACCEPT_DRAFT":
      return {
        draft: { ...draft, status: "FINALIZED", review: { ...closed, can_export: true } },
        reviewedAt,
      };
    case "REJECT_DRAFT":
      return { draft: { ...draft, status: "REJECTED", review: closed }, reviewedAt };
    case "REQUEST_CORRECTION":
      return {
        draft: { ...draft, status: "RUNNING", review: closed },
        next: {
          ...draft,
          draft_revision: draft.draft_revision + 1,
          warnings: [...draft.warnings, "Illustrative revision: its content did not change."],
        },
      };
  }
}

/** The rules proposed to the backend for a draft, its review and its export. */
export function createReviewHandlers(
  drafts: Draft[],
  evidence: Evidence[],
  onChange: (draft: Draft) => void,
  /** Nobody can review or export the draft of a cancelled run. */
  isCancelled: (runId: string) => boolean,
) {
  const entries = new Map<string, Entry>(drafts.map((draft) => [draft.run_id, { draft }]));
  const find = (runId: string): Entry | undefined => {
    const entry = entries.get(runId);
    if (!entry || !isCancelled(runId)) return entry;
    return { draft: { ...entry.draft, status: "CANCELLED", review: closed } };
  };
  const answers = new Map<string, { fingerprint: string; result: ReviewResult }>();
  const notFound = () => problem(404, "Not Found", "Draft not found.");

  return [
    http.get("*/v1/runs/:runId/draft", ({ params }) => {
      const runId = String(params.runId);
      const entry = find(runId);
      if (!entry) return notFound();
      if (entry.next) {
        entries.set(runId, { draft: entry.next });
        onChange(entry.next);
      }
      return HttpResponse.json(entry.draft);
    }),
    http.post("*/v1/runs/:runId/review", async ({ params, request }) => {
      const runId = String(params.runId);
      const key = request.headers.get("Idempotency-Key")?.trim();
      if (!key) {
        return problem(422, "Unprocessable Entity", "Idempotency-Key header is required.");
      }
      const entry = find(runId);
      if (!entry) return notFound();
      const body = (await request.json()) as ReviewRequest;
      const slot = `${runId}:${key}`;
      const fingerprint = JSON.stringify(body);
      const existing = answers.get(slot);
      if (existing) {
        return existing.fingerprint === fingerprint
          ? HttpResponse.json(existing.result)
          : problem(409, "Conflict", "Idempotency-Key already used with another request.");
      }
      const { draft } = entry;
      if (
        body.expected_draft_revision !== draft.draft_revision ||
        !draft.review.allowed_decisions.includes(body.decision)
      ) {
        return problem(409, "Conflict", "The draft cannot take this decision now.");
      }
      if (body.decision === "REQUEST_CORRECTION" && body.corrections.length === 0) {
        return problem(422, "Unprocessable Entity", "A correction is required.");
      }
      const reviewedAt = new Date().toISOString();
      const decided = decide(entry, body, reviewedAt);
      entries.set(runId, decided);
      onChange(decided.draft);
      const result: ReviewResult = {
        run_id: runId,
        draft_revision: draft.draft_revision,
        decision: body.decision,
        status: decided.draft.status,
        reviewed_at: reviewedAt,
      };
      answers.set(slot, { fingerprint, result });
      return HttpResponse.json(result);
    }),
    http.get("*/v1/runs/:runId/export", ({ params }) => {
      const entry = find(String(params.runId));
      if (!entry) return notFound();
      const { draft, reviewedAt } = entry;
      if (!draft.review.can_export) {
        return problem(409, "Conflict", "Only a reviewed draft can be exported.");
      }
      const cited = new Set(draft.requirements.flatMap((item) => item.evidence_ids));
      return HttpResponse.json({
        notice: "Synthetic data. Not a clinical or payer approval.",
        run_id: draft.run_id,
        case_id: draft.case_id,
        draft_revision: draft.draft_revision,
        reviewed_by: "actor_syn_fixture_reviewer",
        reviewed_at: reviewedAt,
        requirements: draft.requirements,
        evidence: evidence.filter((item) => cited.has(item.evidence_id)),
      });
    }),
  ];
}
