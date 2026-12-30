import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";

import { createEvidenceApi, type EvidenceApi } from "../../api/evidence";
import { createDraftsApi, type Draft, type DraftsApi } from "../../api/proposed/drafts";
import { anyEvidenceSchema } from "../../api/proposed/recordEvidence";
import { openApp } from "../../app/testing";
import { createDraftHandlers, fixtureDraft, readyDraft } from "../../fixtures/drafts";
import { problem } from "../../fixtures/handlers";
import { saveFile } from "../../shared/saveFile";

vi.mock("../../shared/saveFile", () => ({ saveFile: vi.fn() }));

const server = setupServer();
let drafts: DraftsApi;
let evidence: EvidenceApi;
let sent: { key: string | null; body: unknown }[];
const REVIEW = "*/v1/runs/:runId/review";
const DRAFT = "*/v1/runs/:runId/draft";

const record = async (request: Request) => {
  sent.push({ key: request.headers.get("Idempotency-Key"), body: await request.clone().json() });
};

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
  drafts = createDraftsApi("http://api.test");
  evidence = createEvidenceApi("http://api.test", { schema: anyEvidenceSchema });
});
beforeEach(() => {
  sent = [];
  server.use(
    // Records every request, then lets the next handler answer.
    http.post(REVIEW, async ({ request }) => {
      await record(request);
    }),
    ...createDraftHandlers(),
  );
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});
afterEach(() => {
  server.resetHandlers();
  vi.restoreAllMocks();
});
afterAll(() => {
  server.close();
});

const open = ({ case_id, run_id }: Draft) =>
  openApp(`/cases/${case_id}/evidence?run=${run_id}`, { drafts, evidence, fixture: true });
const button = (name: string | RegExp) => screen.findByRole("button", { name });
const dialog = async () => within(await screen.findByRole("alertdialog"));

/** The next review is answered this way, after the request was recorded. */
function answerOnce(answer: () => Response) {
  server.use(
    http.post(
      REVIEW,
      async ({ request }) => {
        await record(request);
        return answer();
      },
      { once: true },
    ),
  );
}

async function writeCorrection() {
  await userEvent.click(await button("Request correction"));
  const form = await dialog();
  await userEvent.selectOptions(form.getByLabelText("Requirement"), "service-date");
  await userEvent.selectOptions(form.getByLabelText("What is wrong"), "The citation is wrong");
  await userEvent.type(form.getByLabelText("Note (optional)"), "Row 5, not row 4");
  return form;
}

it("says why a blocked draft cannot be marked as reviewed", async () => {
  open(fixtureDraft);
  const accept = await button("Mark draft as reviewed");
  expect(accept).toHaveAttribute("aria-disabled", "true");
  expect(accept).toHaveAccessibleDescription(
    /dated-report: The document is missing\..*service-date: The sources disagree\./,
  );
  await userEvent.click(accept);
  expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
});

it("offers no decision to someone who can only read", async () => {
  const review = { allowed_decisions: [], blockers: [], can_export: false };
  server.use(http.get(DRAFT, () => HttpResponse.json({ ...readyDraft, review })));
  open(readyDraft);
  expect(await button("Mark draft as reviewed")).toHaveAccessibleDescription(
    "With your current access, you cannot mark this draft as reviewed.",
  );
  expect(screen.queryByRole("button", { name: "Request correction" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Reject draft" })).not.toBeInTheDocument();
});

it("shows a draft as reviewed only after the server confirms, then exports it", async () => {
  let confirm = () => {};
  const waiting = new Promise<void>((resolve) => {
    confirm = resolve;
  });
  server.use(
    http.post(REVIEW, async () => {
      await waiting;
    }),
  );
  open(readyDraft);
  await userEvent.click(await button("Mark draft as reviewed"));
  const form = await dialog();
  await userEvent.click(form.getByRole("button", { name: "Mark as reviewed" }));
  // A second click must not send another decision.
  await userEvent.click(await form.findByRole("button", { name: "Recording…" }));
  expect(screen.queryByText("Finalized")).not.toBeInTheDocument();
  confirm();

  expect(await screen.findByText("Finalized")).toBeInTheDocument();
  expect(screen.getByText(/^Marked as reviewed, revision 1/)).toBeInTheDocument();
  await waitFor(() => {
    expect(screen.getByRole("heading", { name: "Review" })).toHaveFocus();
  });
  expect(sent).toEqual([
    {
      key: expect.any(String) as string,
      body: { expected_draft_revision: 1, decision: "ACCEPT_DRAFT" },
    },
  ]);

  await userEvent.click(await button("Export reviewed draft (JSON)"));
  await waitFor(() => {
    expect(saveFile).toHaveBeenCalledOnce();
  });
  const [content, type, name] = vi.mocked(saveFile).mock.lastCall ?? [];
  expect([type, name]).toEqual(["application/json", "run_syn_fixture_ready-revision-1.json"]);
  expect(JSON.parse(new TextDecoder().decode(content))).toMatchObject({
    draft_revision: 1,
    reviewed_by: "actor_syn_fixture_reviewer",
  });
});

it("says when the export fails", async () => {
  server.use(
    http.get(DRAFT, () =>
      HttpResponse.json({
        ...readyDraft,
        status: "FINALIZED",
        review: { allowed_decisions: [], blockers: [], can_export: true },
      }),
    ),
    http.get("*/v1/runs/:runId/export", () => problem(409, "Conflict", "Internal")),
  );
  open(readyDraft);
  await userEvent.click(await button("Export reviewed draft (JSON)"));
  expect(await screen.findByRole("alert")).toHaveTextContent("Nothing was exported.");
  expect(screen.queryByText("Internal")).not.toBeInTheDocument();
});

it("sends structured corrections, and asks to read the new revision", async () => {
  const { client } = open(fixtureDraft);
  const form = await writeCorrection();
  await userEvent.click(form.getByRole("button", { name: "Add another correction" }));
  // The second one is empty, so nothing is sent.
  await userEvent.click(form.getByRole("button", { name: "Request correction" }));
  expect(sent).toEqual([]);
  await userEvent.click(form.getByRole("button", { name: "Remove correction 2" }));
  await userEvent.click(form.getByRole("button", { name: "Request correction" }));

  expect(await screen.findByText(/A new revision is being prepared/)).toBeInTheDocument();
  expect(sent.map(({ body }) => body)).toEqual([
    {
      expected_draft_revision: 2,
      decision: "REQUEST_CORRECTION",
      corrections: [
        { requirement_id: "service-date", reason: "WRONG_CITATION", note: "Row 5, not row 4" },
      ],
    },
  ]);

  await client.invalidateQueries();
  await userEvent.click(await button("I have read revision 3"));
  await userEvent.click(await button("Request correction"));
  const next = await dialog();
  expect(next.getByText("Draft revision").nextSibling).toHaveTextContent("3");
  expect(next.getByLabelText("Note (optional)")).toHaveValue("");
});

it("keeps the text after a 409, and asks to read the new revision first", async () => {
  open(fixtureDraft);
  const form = await writeCorrection();
  answerOnce(() => problem(409, "Conflict", "Internal"));
  server.use(http.get(DRAFT, () => HttpResponse.json({ ...fixtureDraft, draft_revision: 3 })));
  await userEvent.click(form.getByRole("button", { name: "Request correction" }));

  expect(await form.findByRole("alert")).toHaveTextContent("Your decision was not recorded.");
  expect(screen.queryByText("Internal")).not.toBeInTheDocument();
  expect(form.queryByRole("button", { name: /Request|Try again/ })).not.toBeInTheDocument();
  await userEvent.click(form.getByRole("button", { name: "Close" }));

  expect(await screen.findByText(/Revision 3 replaced revision 2/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Request correction" })).not.toBeInTheDocument();
  await userEvent.click(await button("I have read revision 3"));
  await userEvent.click(await button("Request correction"));
  const again = await dialog();
  expect(again.queryByRole("alert")).not.toBeInTheDocument();
  expect(again.getByLabelText("Requirement")).toHaveValue("service-date");
  expect(again.getByLabelText("Note (optional)")).toHaveValue("Row 5, not row 4");
});

it("keeps the text when the draft cannot be updated", async () => {
  const { client } = open(fixtureDraft);
  const form = await writeCorrection();
  await userEvent.click(form.getByRole("button", { name: "Cancel" }));
  server.use(http.get(DRAFT, () => problem(500, "Error", "Internal")));
  await client.invalidateQueries();
  expect(await screen.findByText("May be outdated")).toBeInTheDocument();
  await userEvent.click(await button("Request correction"));
  expect((await dialog()).getByLabelText("Note (optional)")).toHaveValue("Row 5, not row 4");
});

it("repeats an unanswered decision with the same key, and a changed one with a new key", async () => {
  open(readyDraft);
  await userEvent.click(await button("Reject draft"));
  const form = await dialog();
  const reason = form.getByLabelText("Reason");
  await userEvent.type(reason, "   ");
  await userEvent.click(form.getByRole("button", { name: "Reject draft" }));
  expect(sent).toEqual([]);

  await userEvent.type(reason, "Wrong run");
  answerOnce(() => problem(500, "Error", "Internal"));
  await userEvent.click(form.getByRole("button", { name: "Reject draft" }));
  expect(await form.findByRole("alert")).toHaveTextContent("Your decision is not confirmed.");
  answerOnce(() => problem(500, "Error", "Internal"));
  await userEvent.click(form.getByRole("button", { name: "Try again" }));
  await waitFor(() => {
    expect(sent).toHaveLength(2);
  });
  await form.findByRole("alert");
  await userEvent.type(reason, " again");
  await userEvent.click(form.getByRole("button", { name: "Try again" }));

  expect(await screen.findByText("Rejected")).toBeInTheDocument();
  expect(sent[1]).toEqual(sent[0]);
  expect(sent[2]?.key).not.toBe(sent[0]?.key);
  expect(sent[2]?.body).toEqual({
    expected_draft_revision: 1,
    decision: "REJECT_DRAFT",
    reason: "Wrong run again",
  });
});

it("removes the draft from the screen when access ended", async () => {
  open(readyDraft);
  await userEvent.click(await button("Mark draft as reviewed"));
  answerOnce(() => problem(401, "Unauthorized", "Internal"));
  server.use(http.get(DRAFT, () => problem(404, "Not Found", "Internal")));
  await userEvent.click((await dialog()).getByRole("button", { name: "Mark as reviewed" }));
  expect(await screen.findByText(/Could not load the draft/)).toBeInTheDocument();
  expect(screen.queryByRole("list", { name: "Requirements" })).not.toBeInTheDocument();
  expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
});
