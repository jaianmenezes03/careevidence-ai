import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";

import { type CasesApi, createCasesApi } from "../../api/cases";
import { openApp } from "../../app/testing";
import { problem } from "../../fixtures/handlers";
import { createWorklistHandlers } from "../../fixtures/worklist";

const server = setupServer();
let cases: CasesApi;
let sent: { key: string | null; body: unknown }[];
const RUNS = "*/v1/cases/:caseId/runs";
const first = "case_syn_fixture_01";

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
  cases = createCasesApi("http://api.test");
});
beforeEach(() => {
  sent = [];
  server.use(
    // Records every request, then lets the next handler answer.
    http.post(RUNS, async ({ request }) => {
      sent.push({
        key: request.headers.get("Idempotency-Key"),
        body: await request.clone().json(),
      });
    }),
    ...createWorklistHandlers(),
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

/** The next start fails this way, after the request was recorded. */
function failOnce(answer: () => Response) {
  server.use(
    http.post(
      RUNS,
      async ({ request }) => {
        sent.push({
          key: request.headers.get("Idempotency-Key"),
          body: await request.clone().json(),
        });
        return answer();
      },
      { once: true },
    ),
  );
}

const button = (name: string) => screen.findByRole("button", { name });
const dialog = () => screen.findByRole("alertdialog", { name: "Start a run?" });
const openCase = (desktop = true) => openApp(`/cases?case=${first}`, { cases, desktop });

async function openDialog() {
  await userEvent.click(await button("Start run"));
  return within(await dialog());
}

it("sends nothing before the confirmation, and then exactly what the dialog showed", async () => {
  openCase();
  const confirm = await openDialog();
  expect(confirm.getByText(first)).toBeInTheDocument();
  expect(confirm.getByText("fictional-policy-referral")).toBeInTheDocument();
  expect(confirm.getByText("baseline-hybrid-v1")).toBeInTheDocument();
  expect(confirm.getByRole("button", { name: "Cancel" })).toHaveFocus();
  const asOf = (await dialog()).querySelector("time")?.dateTime;
  expect(sent).toHaveLength(0);

  await userEvent.click(confirm.getByRole("button", { name: "Start run" }));
  const run = await screen.findByRole("region", { name: "Run accepted" });
  expect(run).toHaveTextContent("QUEUED");
  expect(run).toHaveTextContent("human review required");
  expect(within(run).getByRole("link")).toHaveAttribute("href", "/ai-lab/runs/run_syn_fixture_1");
  await waitFor(() => {
    expect(run).toHaveFocus();
  });
  expect(sent.map(({ body }) => body)).toEqual([
    {
      policy_id: "fictional-policy-referral",
      as_of: asOf,
      configuration_id: "baseline-hybrid-v1",
    },
  ]);
  expect(sent[0]?.key).toBeTruthy();
});

it("cancels without a request and returns the focus", async () => {
  openCase();
  const confirm = await openDialog();
  await userEvent.click(confirm.getByRole("button", { name: "Cancel" }));
  await waitFor(async () => {
    expect(await button("Start run")).toHaveFocus();
  });
  expect(sent).toHaveLength(0);
});

it("sends one request while the first is pending, and keeps the focus in the dialog", async () => {
  let release: () => void = () => undefined;
  const wait = new Promise<void>((resolve) => {
    release = resolve;
  });
  server.use(
    http.post(RUNS, async () => {
      sent.push({ key: null, body: null });
      await wait;
      return problem(503, "Title", "Detail");
    }),
  );
  openCase();
  const confirm = await openDialog();
  await userEvent.click(confirm.getByRole("button", { name: "Start run" }));
  const pending = await confirm.findByRole("button", { name: "Starting…" });
  expect(pending).toHaveFocus();
  await userEvent.click(pending);
  await userEvent.keyboard("{Enter}");
  expect(sent).toHaveLength(1);
  release();
  expect(await confirm.findByRole("alert")).toBeInTheDocument();
});

it.each([
  ["a network failure", () => HttpResponse.error()],
  ["a 503", () => problem(503, "Title", "Internal")],
  ["a 500", () => problem(500, "Title", "Internal")],
])("sends the same command again after %s, even if the case was closed", async (_, answer) => {
  failOnce(answer);
  const router = openCase();
  const confirm = await openDialog();
  await userEvent.click(confirm.getByRole("button", { name: "Start run" }));
  const alert = await confirm.findByRole("alert");
  expect(alert).toHaveTextContent("The start of the run is not confirmed.");
  expect(alert).toHaveTextContent("Trying again does not create a second run.");
  expect(alert).not.toHaveTextContent("Internal");

  await userEvent.click(confirm.getByRole("button", { name: "Close" }));
  await userEvent.click(await screen.findByRole("link", { name: "case_syn_fixture_02" }));
  expect(await screen.findByText("patient_syn_fixture_02", { selector: "dd" })).toBeVisible();
  await router.navigate(-1);
  await userEvent.click(within(await reopened()).getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("region", { name: "Run accepted" })).toBeInTheDocument();
  expect(sent).toHaveLength(2);
  expect(sent[1]).toEqual(sent[0]);
});

async function reopened() {
  await screen.findByText("patient_syn_fixture_01", { selector: "dd" });
  await userEvent.click(await button("Start run"));
  return dialog();
}

it.each([409, 422])(
  "after a %i, offers no retry and starts over with a new key",
  async (status) => {
    failOnce(() => problem(status, "Title", "Detail"));
    openCase();
    const confirm = await openDialog();
    await userEvent.click(confirm.getByRole("button", { name: "Start run" }));
    expect(await confirm.findByRole("alert")).toHaveTextContent("The run did not start.");
    expect(confirm.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
    await userEvent.click(confirm.getByRole("button", { name: "Close" }));

    const again = await openDialog();
    expect(again.queryByRole("alert")).not.toBeInTheDocument();
    await userEvent.click(again.getByRole("button", { name: "Start run" }));
    expect(await screen.findByRole("region", { name: "Run accepted" })).toBeInTheDocument();
    expect(sent).toHaveLength(2);
    expect(sent[1]?.key).not.toBe(sent[0]?.key);
  },
);

it("removes the case from the screen when access has ended", async () => {
  openCase();
  const confirm = await openDialog();
  const denied = () => problem(401, "Title", "Detail");
  server.use(http.get("*/v1/cases", denied), http.get("*/v1/cases/:caseId", denied));
  failOnce(denied);
  await userEvent.click(confirm.getByRole("button", { name: "Start run" }));
  await waitFor(() => {
    expect(screen.queryByText("patient_syn_fixture_01")).not.toBeInTheDocument();
  });
  expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
});

it("explains a 401 when the role can read the case but not start a run", async () => {
  openCase();
  const confirm = await openDialog();
  failOnce(() => problem(401, "Title", "Detail"));
  await userEvent.click(confirm.getByRole("button", { name: "Start run" }));
  expect(await confirm.findByRole("alert")).toHaveTextContent("your role cannot start runs");
  expect(confirm.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
  expect(screen.getByText("patient_syn_fixture_01", { selector: "dd" })).toBeInTheDocument();
});

it("shows the accepted run again instead of offering a second one", async () => {
  openCase(false);
  const confirm = await openDialog();
  await userEvent.click(confirm.getByRole("button", { name: "Start run" }));
  await screen.findByRole("region", { name: "Run accepted" });
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  await userEvent.click(await screen.findByRole("link", { name: first }));
  const run = await screen.findByRole("region", { name: "Run accepted" });
  expect(run).toHaveTextContent("run_syn_fixture_1");
  expect(screen.queryByRole("button", { name: "Start run" })).not.toBeInTheDocument();
});
