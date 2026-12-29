// @vitest-environment node
import { setupServer } from "msw/node";
import { afterAll, beforeAll, beforeEach, expect, it } from "vitest";

import { createDraftsApi, type DraftsApi } from "../api/proposed/drafts";
import { createWorklistApi, type RunStatus, type WorklistApi } from "../api/proposed/worklist";
import { createDraftHandlers } from "./drafts";
import { createWorklistHandlers } from "./worklist";

// The inbox and the drafts are written apart, so this keeps them telling the same story.
const server = setupServer();
let drafts: DraftsApi;
let worklist: WorklistApi;

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
  drafts = createDraftsApi("http://api.test");
  worklist = createWorklistApi("http://api.test");
});
beforeEach(() => {
  const reviewed = new Map<string, RunStatus>();
  server.resetHandlers(
    ...createDraftHandlers((draft) => reviewed.set(draft.run_id, draft.status)),
    ...createWorklistHandlers(reviewed),
  );
});
afterAll(() => {
  server.close();
});

it("gives every reviewable case a draft with the same status and counts", async () => {
  const { items } = await worklist.list({});
  const withDraft = items.filter((item) => item.draft_run_id !== null);
  const reviewable = items.filter(({ run_status: status }) =>
    ["AWAITING_REVIEW", "FINALIZED"].includes(status ?? ""),
  );
  expect(withDraft).toEqual(reviewable);
  for (const item of withDraft) {
    const draft = await drafts.get(item.case_id, item.draft_run_id ?? "");
    const count = (status: string) =>
      draft.requirements.filter((requirement) => requirement.status === status).length;
    expect(draft.status).toBe(item.run_status);
    expect(item.requirements).toEqual({
      present: count("PRESENT"),
      missing: count("MISSING"),
      contradictory: count("CONTRADICTORY"),
      unverified: count("UNVERIFIED"),
    });
    for (const id of draft.requirements.flatMap((requirement) => requirement.evidence_ids)) {
      expect((await drafts.getEvidence(id)).evidence_id).toBe(id);
    }
  }
});

it("moves a case to the closed queue when its draft is reviewed", async () => {
  await drafts.review(
    "run_syn_fixture_case_04",
    { decision: "ACCEPT_DRAFT", expected_draft_revision: 1 },
    "key",
  );
  const closed = await worklist.list({ queue: "closed" });
  expect(closed.items.map((item) => item.case_id)).toContain("case_syn_fixture_04");
  expect((await worklist.get("case_syn_fixture_04")).run_status).toBe("FINALIZED");
});
