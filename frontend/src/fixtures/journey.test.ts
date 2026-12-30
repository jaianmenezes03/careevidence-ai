// @vitest-environment node
import { setupServer } from "msw/node";
import { afterAll, beforeAll, beforeEach, expect, it } from "vitest";

import { createEvidenceApi, type EvidenceApi } from "../api/evidence";
import { createDraftsApi, type DraftsApi } from "../api/proposed/drafts";
import { anyEvidenceSchema } from "../api/proposed/recordEvidence";
import { createRunsApi, type RunsApi } from "../api/proposed/runs";
import { createWorklistApi, type RunStatus, type WorklistApi } from "../api/proposed/worklist";
import { loadRun } from "../features/runs/loadRun";
import { createDraftHandlers } from "./drafts";
import { createRunFixtures } from "./runs";
import { createWorklistHandlers } from "./worklist";

// The inbox and the drafts are written apart, so this keeps them telling the same story.
const server = setupServer();
let drafts: DraftsApi;
let evidence: EvidenceApi;
let runs: RunsApi;
let fixtures: ReturnType<typeof createRunFixtures>;
let worklist: WorklistApi;

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
  drafts = createDraftsApi("http://api.test");
  evidence = createEvidenceApi("http://api.test", { schema: anyEvidenceSchema });
  runs = createRunsApi("http://api.test");
  worklist = createWorklistApi("http://api.test");
});
beforeEach(() => {
  const statuses = new Map<string, RunStatus>();
  fixtures = createRunFixtures({ onCancelled: (runId, status) => statuses.set(runId, status) });
  server.resetHandlers(
    ...createDraftHandlers((draft) => {
      statuses.set(draft.run_id, draft.status);
      fixtures.updateDraft(draft);
    }, fixtures.isCancelled),
    ...createWorklistHandlers(statuses, fixtures.accept),
    ...fixtures.handlers,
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
      expect((await evidence.get(id, item.draft_run_id)).evidence_id).toBe(id);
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

it("gives every case with a run its events, with the same status and draft", async () => {
  const { items } = await worklist.list({});
  for (const item of items) {
    expect(item.latest_run_id === null).toBe(item.run_status === null);
    if (item.latest_run_id === null) continue;
    const { run, hasAllEvents } = await loadRun(runs, item.latest_run_id);
    expect(hasAllEvents).toBe(true);
    expect(run.case_id).toBe(item.case_id);
    expect(run.status).toBe(item.run_status);
    expect(run.draft_revision > 0).toBe(item.draft_run_id === item.latest_run_id);
  }
});

it("closes the draft of a run that was cancelled during a correction", async () => {
  const runId = "run_syn_fixture_case_04";
  const accept = { decision: "ACCEPT_DRAFT", expected_draft_revision: 1 } as const;
  await drafts.review(
    runId,
    {
      decision: "REQUEST_CORRECTION",
      expected_draft_revision: 1,
      corrections: [{ requirement_id: "referral-form", reason: "WRONG_STATUS", note: "note" }],
    },
    "correction",
  );
  await runs.cancel(runId, "key");
  // The same request again, and another one: neither is a second cancel.
  await runs.cancel(runId, "key");
  await runs.cancel(runId, "other");
  fixtures.finishCancel(runId);
  expect((await loadRun(runs, runId)).run.status).toBe("CANCELLED");
  expect((await drafts.get("case_syn_fixture_04", runId)).review.allowed_decisions).toEqual([]);
  await expect(drafts.review(runId, accept, "accept")).rejects.toMatchObject({ kind: "conflict" });
  expect((await worklist.list({ queue: "needs_run" })).items.map((item) => item.case_id)).toContain(
    "case_syn_fixture_04",
  );
  const { items } = await runs.getEvents(runId, 0);
  const all = [...items, ...(await runs.getEvents(runId, 20)).items] as { type: string }[];
  expect(all.filter(({ type }) => type === "run.cancel_requested")).toHaveLength(1);
});
