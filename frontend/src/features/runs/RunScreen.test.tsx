import { onlineManager } from "@tanstack/react-query";
import { act, cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";

import { createRunsApi, type RunsApi } from "../../api/proposed/runs";
import { openApp, withoutStream } from "../../app/testing";
import { fixtureDraft } from "../../fixtures/drafts";
import { problem } from "../../fixtures/handlers";
import { recordedEvents } from "../../fixtures/runEvents";
import { createRunFixtures, RUNNING_RUN_ID } from "../../fixtures/runs";

const server = setupServer();
let fixtures: ReturnType<typeof createRunFixtures>;
let runs: RunsApi;
const REVIEW_RUN = `/ai-lab/runs/${fixtureDraft.run_id}`;
const RUNNING_RUN = `/ai-lab/runs/${RUNNING_RUN_ID}`;

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
  runs = withoutStream(createRunsApi("http://api.test"));
});
beforeEach(() => {
  fixtures = createRunFixtures();
  server.resetHandlers(...fixtures.handlers);
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});
afterEach(() => {
  onlineManager.setOnline(true);
  vi.restoreAllMocks();
});
afterAll(() => {
  server.close();
});

const open = (path: string) => openApp(path, { runs, fixture: true });
const refetch = (app: ReturnType<typeof open>) =>
  act(() => app.client.refetchQueries({ queryKey: ["test", "run"] }));
const events = async () =>
  within(await screen.findByRole("list", { name: "Events" })).getAllByRole("listitem");

it("shows the state of the run, its draft and every event", async () => {
  open(REVIEW_RUN);
  expect(screen.getByText("Loading the run…")).toBeInTheDocument();
  expect(await events()).toHaveLength(recordedEvents.length);
  expect(screen.getByRole("status")).toHaveTextContent("Awaiting review");
  expect(screen.getByText("6 ended, of 6 known so far")).toBeInTheDocument();
  expect(
    screen.getByText("Jan 19, 2026, 10:20:07.1 AM UTC", { selector: "dd time" }),
  ).toBeVisible();
  expect(screen.getByRole("link", { name: "Open revision 2" })).toHaveAttribute(
    "href",
    `/cases/${fixtureDraft.case_id}/evidence?run=${fixtureDraft.run_id}`,
  );
  expect(screen.getByText(/every 30 seconds/)).toBeInTheDocument();
  expect(document.title).toBe("Live execution | CareEvidence AI");
});

it("leads to the cost of the run only when there is one to read", async () => {
  open(REVIEW_RUN);
  await events();
  expect(screen.queryByRole("link", { name: "Cost of this run" })).not.toBeInTheDocument();
  cleanup();
  openApp(REVIEW_RUN, { runs, fixture: true, usage: { get: () => new Promise(() => undefined) } });
  expect(await screen.findByRole("link", { name: "Cost of this run" })).toHaveAttribute(
    "href",
    `/ai-lab/routing?run=${fixtureDraft.run_id}`,
  );
});

it("leads to the permissions of the run only when there are some to read", async () => {
  const name = "Permissions of this run";
  open(REVIEW_RUN);
  await events();
  expect(screen.queryByRole("link", { name })).not.toBeInTheDocument();
  cleanup();
  const permissions = { get: () => new Promise<never>(() => undefined) };
  openApp(REVIEW_RUN, { runs, fixture: true, permissions });
  expect(await screen.findByRole("link", { name })).toHaveAttribute(
    "href",
    `/governance/permissions?run=${fixtureDraft.run_id}`,
  );
});

it("filters the events in the address and keeps the total", async () => {
  const router = open(REVIEW_RUN);
  await events();
  await userEvent.selectOptions(screen.getByLabelText("Show"), "Requirements");
  expect(router.state.location.search).toBe("?events=requirements");
  const visible = await events();
  expect(visible).toHaveLength(6);
  expect(visible[3]).toHaveTextContent("Requirement service-date: Contradictory");
  expect(
    screen.getByText(`6 of ${String(recordedEvents.length)} events, the oldest first`),
  ).toBeInTheDocument();
  await userEvent.selectOptions(screen.getByLabelText("Show"), "All events");
  expect(router.state.location.search).toBe("");
});

it("links a requirement and a cited source to the draft", async () => {
  open(REVIEW_RUN);
  await events();
  const target = (name: string) =>
    new URL(screen.getByRole<HTMLAnchorElement>("link", { name }).href).searchParams;
  expect(target("service-date").get("requirement")).toBe("service-date");
  expect(target("ev_syn_fixture_form").get("citation")).toBe("ev_syn_fixture_form");
});

it("shows a running run without a draft, and its retry", async () => {
  open(RUNNING_RUN);
  await events();
  expect(screen.getByRole("status")).toHaveTextContent("Running");
  expect(screen.getByText("No draft yet")).toBeInTheDocument();
  expect(screen.getByText(/will try again/)).toHaveTextContent("(dependency_timeout)");
  expect(screen.getByText(/every 5 seconds/)).toBeInTheDocument();
});

it("shows new events and stops when the run ends", async () => {
  const app = open(REVIEW_RUN);
  await events();
  fixtures.updateDraft({ ...fixtureDraft, status: "FINALIZED" });
  await refetch(app);
  await vi.waitFor(() => {
    expect(screen.getByRole("status")).toHaveTextContent("Finalized");
  });
  expect(await events()).toHaveLength(recordedEvents.length + 1);
  expect(screen.getByText(/has ended, so the page no longer checks/)).toBeInTheDocument();
});

it("keeps the last state and says that it may be old when the API fails", async () => {
  const app = open(RUNNING_RUN);
  await events();
  server.use(http.get("*/v1/runs/:id", () => problem(503, "Title", "Internal")));
  await refetch(app);
  expect(screen.getByRole("alert")).toHaveTextContent("May be outdated");
  expect(await events()).not.toHaveLength(0);
  expect(screen.queryByText(/checks for updates/)).not.toBeInTheDocument();
});

it("keeps the last state and says that it may be old when offline", async () => {
  const app = open(RUNNING_RUN);
  await events();
  act(() => {
    onlineManager.setOnline(false);
  });
  void app.client.refetchQueries({ queryKey: ["test", "run"] });
  expect(await screen.findByRole("alert")).toHaveTextContent("You are offline");
  expect(await events()).not.toHaveLength(0);
});

it.each([401, 404])("removes the run from the screen when access ends with %i", async (status) => {
  const app = open(RUNNING_RUN);
  await events();
  expect(screen.getByText(RUNNING_RUN_ID, { selector: "dd *" })).toBeInTheDocument();
  server.use(http.get("*/v1/runs/:id", () => problem(status, "Title", "Internal")));
  await refetch(app);
  expect(screen.getByRole("alert")).toHaveTextContent("No access");
  expect(screen.queryByText(RUNNING_RUN_ID, { selector: "dd *" })).not.toBeInTheDocument();
  expect(screen.queryByRole("list", { name: "Events" })).not.toBeInTheDocument();
});

it("says that a run does not exist", async () => {
  open("/ai-lab/runs/run_unknown");
  expect(await screen.findByRole("alert")).toHaveTextContent("It does not exist, or you do not");
});

it("follows a run that was just accepted", async () => {
  fixtures.accept({
    run_id: "run_new",
    case_id: "case_syn_fixture_02",
    status: "QUEUED",
    policy_id: "policy",
    as_of: "2026-01-19T10:20:00Z",
    configuration_id: "configuration",
    draft_revision: 0,
    trace_id: "req_fixture",
    warnings: [],
  });
  open("/ai-lab/runs/run_new");
  expect(await screen.findByText("Queued")).toBeInTheDocument();
  expect(screen.getByText("None yet")).toBeInTheDocument();
  expect(screen.getByText("0 of 0 events, the oldest first")).toBeInTheDocument();
});

it("shows the tasks as a tree and the same times in a table", async () => {
  open(REVIEW_RUN);
  await events();
  const tree = screen.getByRole("list", { name: "Tasks" });
  const names = within(tree)
    .getAllByRole("button")
    .map((button) => button.textContent);
  expect(names).toEqual([
    "runSucceeded",
    "contextSucceeded",
    "policySucceeded",
    "retrievalSucceeded",
    "verificationSucceeded",
    "correctionSkipped",
  ]);
  expect(within(tree).getAllByRole("list")).toHaveLength(1);
  // The legend names only the kinds of bar on the screen.
  const legend = screen.getAllByRole("listitem", { hidden: true }).map((item) => item.textContent);
  expect(legend).toContain("Failed");
  expect(legend).not.toContain("End not recorded");

  await userEvent.click(screen.getByText("Times of each attempt"));
  const rows = within(screen.getByRole("table")).getAllByRole("row");
  expect(rows).toHaveLength(7);
  expect(rows[4]).toHaveTextContent(/^retrieval1Failed \(dependency_timeout\)0\.8 s/);
});

it("says that a running attempt has no end yet", async () => {
  open(RUNNING_RUN);
  await events();
  await userEvent.click(screen.getByText("Times of each attempt"));
  const rows = within(screen.getByRole("table")).getAllByRole("row");
  expect(rows.at(-1)).toHaveTextContent(/^retrieval2Running0 s so far.*Not yet$/);
  expect(screen.getByTestId("span-retrieval-2")).toHaveAttribute("data-kind", "open");
});

it("shows only the events of the chosen task, and all of them again", async () => {
  const router = open(`${REVIEW_RUN}?events=sources`);
  await events();
  const button = screen.getByRole("button", { name: /^retrieval/ });
  button.focus();
  await userEvent.keyboard("{Enter}");
  expect(router.state.location.search).toBe("?task=retrieval");
  expect(button).toHaveAttribute("aria-pressed", "true");
  expect(await events()).toHaveLength(5);

  await userEvent.click(screen.getByRole("button", { name: "Show all events" }));
  expect(await events()).toHaveLength(recordedEvents.length);
  expect(screen.getByRole("heading", { name: "Events" })).toHaveFocus();
  expect(button).toHaveAttribute("aria-pressed", "false");
});

it("ignores a task in the address that the run does not have", async () => {
  open(`${REVIEW_RUN}?task=unknown`);
  expect(await events()).toHaveLength(recordedEvents.length);
});
