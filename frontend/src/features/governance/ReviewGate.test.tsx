import { act, cleanup, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ApiError } from "../../api/errors";
import type { Draft, DraftsApi } from "../../api/proposed/drafts";
import { openApp } from "../../app/testing";
import { fixtureDraft, readyDraft } from "../../fixtures/drafts";
import { permissionsOf } from "../../fixtures/permissions";
import { recordedStart } from "../../fixtures/runEvents";

beforeEach(() => {
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const BLOCKED = "This draft cannot be marked as reviewed yet:";
const closed: Draft["review"] = { allowed_decisions: [], blockers: [], can_export: false };

function open(draft: Draft | ApiError, path = "/governance/permissions") {
  const get = vi.fn<DraftsApi["get"]>(() =>
    draft instanceof ApiError ? Promise.reject(draft) : Promise.resolve(draft),
  );
  const review = vi.fn<DraftsApi["review"]>();
  const { run_id, case_id } = draft instanceof ApiError ? fixtureDraft : draft;
  const app = openApp(`${path}?run=${run_id}`, {
    fixture: true,
    drafts: { get, review, getExport: vi.fn() },
    audit: { list: (id) => Promise.resolve({ run_id: id, items: [], next_after: null }) },
    permissions: {
      get: () => Promise.resolve(permissionsOf({ ...recordedStart, run_id, case_id })),
    },
  });
  return { app, get, review };
}
const gate = async () => within(await screen.findByRole("region", { name: "Review gate" }));
const blockers = async () =>
  within((await screen.findByText(BLOCKED)).parentElement as HTMLElement)
    .getAllByRole("listitem")
    .map((item) => item.textContent);

it("shows the revision, each requirement and the same blockers as the evidence review", async () => {
  open(fixtureDraft);
  const view = await gate();
  expect(await view.findByText("Revision 2")).toBeInTheDocument();
  expect(view.getByText("Awaiting review")).toBeInTheDocument();
  expect(view.getByText("4 of 6 present, 1 missing, 1 contradictory")).toBeInTheDocument();
  const requirements = within(view.getByRole("list", { name: "Requirements of the draft" }));
  expect(requirements.getAllByRole("listitem").map((item) => item.textContent)).toContain(
    "dated-reportMissing",
  );
  const here = await blockers();
  expect(here).toEqual([
    "dated-report: The document is missing.",
    "service-date: The sources disagree.",
  ]);
  cleanup();
  open(fixtureDraft, `/cases/${fixtureDraft.case_id}/evidence`);
  expect(await blockers()).toEqual(here);
});

it("leads to the evidence review and offers no decision", async () => {
  const { review } = open(readyDraft);
  const view = await gate();
  const address = `/cases/${readyDraft.case_id}/evidence?run=${readyDraft.run_id}`;
  expect(await view.findByRole("link", { name: "Open the evidence review" })).toHaveAttribute(
    "href",
    address,
  );
  expect(view.getByRole("link", { name: "referral-form" })).toHaveAttribute(
    "href",
    `${address}&requirement=referral-form`,
  );
  expect(view.getByText(/Nothing blocks this draft/)).toBeInTheDocument();
  expect(view.getByText(/not a clinical or payer approval/)).toBeInTheDocument();
  expect(view.queryByRole("button")).not.toBeInTheDocument();
  expect(review).not.toHaveBeenCalled();
});

it("does not call a draft free when this person may not accept it", async () => {
  open({ ...readyDraft, review: closed });
  const view = await gate();
  expect(await view.findByText(/With your current access/)).toBeInTheDocument();
  expect(view.queryByText(/Nothing blocks/)).not.toBeInTheDocument();
});

it("replaces the old revision with the new one", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const { get } = open({ ...fixtureDraft, status: "RUNNING", review: closed });
  const view = await gate();
  expect(await view.findByText(/A new revision is being prepared/)).toBeInTheDocument();
  expect(view.queryByText(/With your current access/)).not.toBeInTheDocument();
  get.mockResolvedValue({ ...fixtureDraft, draft_revision: 3 });
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect(await view.findByText("Revision 3")).toBeInTheDocument();
  expect(view.queryByText("Revision 2")).not.toBeInTheDocument();
});

it.each<[Draft["status"], RegExp]>([
  ["FINALIZED", /A person reviewed revision 2/],
  ["REJECTED", /This draft was rejected/],
  ["CANCELLED", /nobody can review this draft/],
  ["FAILED", /nobody can review this draft/],
])("says what became of a draft that is %s", async (status, text) => {
  open({ ...fixtureDraft, status, review: closed });
  const view = await gate();
  expect(await view.findByText(text)).toBeInTheDocument();
  expect(view.queryByText(/Nothing blocks|With your current access/)).not.toBeInTheDocument();
  // Said once, also when the outcome already says it.
  expect(view.getAllByText(/not a clinical or payer approval/)).toHaveLength(1);
});

it("says when there is no draft, and keeps the permissions", async () => {
  open(new ApiError("not-found"));
  expect(await (await gate()).findByText(/There is no draft to review/)).toBeInTheDocument();
  expect(screen.getByText("get_patient_context")).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it("does not take a failure for a missing draft", async () => {
  open(new ApiError("unavailable"));
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not load the draft");
  expect(screen.queryByText(/There is no draft/)).not.toBeInTheDocument();
});

it("takes the draft away when the access to it ends", async () => {
  const { app, get } = open(fixtureDraft);
  await screen.findByText("Revision 2");
  get.mockRejectedValue(new ApiError("not-found"));
  await act(() => app.client.refetchQueries());
  expect(await screen.findByRole("alert")).toHaveTextContent("No access");
  expect(screen.queryByText("Revision 2")).not.toBeInTheDocument();
  expect(screen.queryByText(BLOCKED)).not.toBeInTheDocument();
});
