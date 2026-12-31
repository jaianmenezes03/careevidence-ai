import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";

import { createRunsApi, type RunsApi } from "../../api/proposed/runs";
import { openApp, withoutStream } from "../../app/testing";
import { fixtureDraft } from "../../fixtures/drafts";
import { problem } from "../../fixtures/handlers";
import { createRunFixtures, RUNNING_RUN_ID } from "../../fixtures/runs";

const server = setupServer();
let fixtures: ReturnType<typeof createRunFixtures>;
let runs: RunsApi;
let keys: (string | null)[];
const CANCEL = "*/v1/runs/:runId/cancel";
const RUNNING_RUN = `/ai-lab/runs/${RUNNING_RUN_ID}`;

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
  runs = withoutStream(createRunsApi("http://api.test"));
});
beforeEach(() => {
  keys = [];
  fixtures = createRunFixtures();
  server.resetHandlers(
    // Records every request, then lets the next handler answer.
    http.post(CANCEL, ({ request }) => {
      keys.push(request.headers.get("Idempotency-Key"));
    }),
    ...fixtures.handlers,
  );
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});
afterEach(() => {
  vi.restoreAllMocks();
});
afterAll(() => {
  server.close();
});

const open = (path = RUNNING_RUN) => openApp(path, { runs, fixture: true });
const refetch = (app: ReturnType<typeof open>) =>
  act(() => app.client.refetchQueries({ queryKey: ["test", "run"] }));
const cancelButton = () => screen.findByRole("button", { name: "Cancel run" });
const status = () => screen.getByRole("status");

async function openDialog() {
  await userEvent.click(await cancelButton());
  return within(await screen.findByRole("alertdialog", { name: "Cancel this run?" }));
}

/** The next cancel fails this way, after its key was recorded. */
function failOnce(answer: (runId: string) => Response | Promise<Response>) {
  server.use(
    http.post(
      CANCEL,
      ({ request, params }) => {
        keys.push(request.headers.get("Idempotency-Key"));
        return answer(String(params.runId));
      },
      { once: true },
    ),
  );
}

it("sends nothing before the confirmation and returns the focus", async () => {
  open();
  const dialog = await openDialog();
  expect(dialog.getByText(RUNNING_RUN_ID)).toBeInTheDocument();
  expect(dialog.getByRole("button", { name: "Keep running" })).toHaveFocus();
  await userEvent.keyboard("{Enter}");
  await waitFor(async () => {
    expect(await cancelButton()).toHaveFocus();
  });
  expect(keys).toEqual([]);
});

it("shows a requested cancel apart from a cancelled run", async () => {
  const app = open();
  const dialog = await openDialog();
  await userEvent.click(dialog.getByRole("button", { name: "Cancel run" }));
  const note = await screen.findByText(/The cancel request was accepted/);
  await waitFor(() => {
    expect(note).toHaveFocus();
  });
  expect(status()).toHaveTextContent("RunningCancel requested");
  expect(screen.queryByRole("button", { name: "Cancel run" })).not.toBeInTheDocument();
  expect(keys).toHaveLength(1);
  expect(keys[0]).toBeTruthy();

  fixtures.finishCancel(RUNNING_RUN_ID);
  await refetch(app);
  expect(await screen.findByText(/The run was cancelled/)).toHaveFocus();
  expect(status()).toHaveTextContent(/^Cancelled$/);
  expect(screen.getByText(/has ended, so the page no longer checks/)).toBeInTheDocument();
});

it.each([
  ["a network failure", () => HttpResponse.error()],
  ["a 503", () => problem(503, "Title", "Internal")],
])("sends the same key again after %s, even if the dialog was closed", async (_, answer) => {
  failOnce(answer);
  open();
  const dialog = await openDialog();
  await userEvent.click(dialog.getByRole("button", { name: "Cancel run" }));
  const alert = await dialog.findByRole("alert");
  expect(alert).toHaveTextContent("The cancel request is not confirmed.");
  expect(alert).not.toHaveTextContent("Internal");
  await userEvent.click(dialog.getByRole("button", { name: "Close" }));

  const again = await openDialog();
  await userEvent.click(again.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText(/The cancel request was accepted/)).toBeInTheDocument();
  expect(keys).toHaveLength(2);
  expect(keys[1]).toBe(keys[0]);
});

it("keeps the dialog and its key when the update of the run also fails", async () => {
  failOnce(() => problem(503, "Title", "Internal"));
  const app = open();
  const dialog = await openDialog();
  await userEvent.click(dialog.getByRole("button", { name: "Cancel run" }));
  await dialog.findByRole("alert");
  server.use(http.get("*/v1/runs/:id", () => problem(503, "Title", "Internal"), { once: true }));
  await refetch(app);
  expect(screen.getByText("May be outdated")).toBeInTheDocument();
  await userEvent.click(dialog.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText(/The cancel request was accepted/)).toBeInTheDocument();
  expect(keys[1]).toBe(keys[0]);
});

it("offers no retry when the lost answer turns out to have worked", async () => {
  failOnce(async (runId) => {
    await runs.cancel(runId, "same-request");
    return HttpResponse.error();
  });
  const app = open();
  const dialog = await openDialog();
  await userEvent.click(dialog.getByRole("button", { name: "Cancel run" }));
  await dialog.findByRole("alert");
  await refetch(app);
  expect(await dialog.findByText(/The cancel request was accepted/)).toBeInTheDocument();
  expect(dialog.queryByRole("alert")).not.toBeInTheDocument();
  expect(dialog.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
});

it("explains a 409 and shows the state that caused it", async () => {
  open();
  const dialog = await openDialog();
  fixtures.updateDraft({ ...fixtureDraft, run_id: RUNNING_RUN_ID, status: "AWAITING_REVIEW" });
  await userEvent.click(dialog.getByRole("button", { name: "Cancel run" }));
  expect(await dialog.findByRole("alert")).toHaveTextContent(
    "The run was not cancelled. It is no longer running.",
  );
  expect(await dialog.findByText("Awaiting review")).toBeInTheDocument();
  expect(dialog.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
  await userEvent.click(dialog.getByRole("button", { name: "Close" }));
  await waitFor(() => {
    expect(screen.getByRole("heading", { name: "Live execution" })).toHaveFocus();
  });
  expect(screen.queryByRole("button", { name: "Cancel run" })).not.toBeInTheDocument();
});

it("explains a 401 when the role can read the run but not cancel it", async () => {
  failOnce(() => problem(401, "Title", "Detail"));
  open();
  const dialog = await openDialog();
  await userEvent.click(dialog.getByRole("button", { name: "Cancel run" }));
  expect(await dialog.findByRole("alert")).toHaveTextContent("your role cannot cancel runs");
  expect(dialog.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
});

it("offers no cancel while a person reviews the draft or after the end", async () => {
  const app = open(`/ai-lab/runs/${fixtureDraft.run_id}`);
  expect(await screen.findByText("6 ended, of 6 known so far")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Cancel run" })).not.toBeInTheDocument();
  await act(() => app.navigate("/ai-lab/runs/run_syn_fixture_case_06"));
  expect(await screen.findByText("Failed", { selector: "[role=status] *" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Cancel run" })).not.toBeInTheDocument();
});

it("leads back to the case", async () => {
  open();
  expect(await screen.findByRole("link", { name: "case_syn_fixture_03" })).toHaveAttribute(
    "href",
    "/cases?case=case_syn_fixture_03",
  );
});
