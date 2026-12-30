import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { createRunsApi } from "../../api/proposed/runs";
import { type CasePage, type CasesApi, createCasesApi, type RunStatus } from "../../api/cases";
import { openApp, withoutStream } from "../../app/testing";
import { problem } from "../../fixtures/handlers";
import { createRunFixtures } from "../../fixtures/runs";
import { createWorklistHandlers } from "../../fixtures/worklist";

const server = setupServer();
let cases: CasesApi;
const id = (number: string) => `case_syn_fixture_${number}`;

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
  cases = createCasesApi("http://api.test");
});
beforeEach(() => {
  // A started run changes the fixtures, so each test gets new ones.
  server.resetHandlers(...createWorklistHandlers());
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});
afterEach(() => {
  vi.restoreAllMocks();
});
afterAll(() => {
  server.close();
});

const open = (path: string) => openApp(path, { cases });
const shownCases = async () =>
  within(await screen.findByRole("table"))
    .getAllByRole("link")
    .map((link) => link.textContent);
const queueNames = () =>
  within(screen.getByRole("navigation", { name: "Queues" }))
    .getAllByRole("link")
    .map((link) => link.textContent);
const queue = (name: RegExp) =>
  within(screen.getByRole("navigation", { name: "Queues" })).getByRole("link", { name });
const row = (number: string) => {
  const found = screen.getByRole("link", { name: id(number) }).closest("tr");
  if (!found) throw new Error("Expected a table row");
  return found;
};

describe("worklist", () => {
  it("shows every case, the last updated first, with the total of each queue", async () => {
    open("/cases");
    expect(await shownCases()).toEqual(["07", "03", "01", "04", "06", "05", "08", "02"].map(id));
    expect(queueNames()).toEqual([
      "All cases 8",
      "Needs a run 2",
      "Running 2",
      "Needs evidence 1",
      "Awaiting review 2",
      "Closed 1",
    ]);
    expect(screen.getByText("8 cases shown")).toBeInTheDocument();
  });

  it("shows counts with their total, and never a zero for what is unknown", async () => {
    open("/cases");
    await screen.findByRole("table");
    expect(row("01")).toHaveTextContent("Awaiting review4 of 6 present1 missing, 1 contradictory");
    expect(row("04")).toHaveTextContent("5 of 5 present");
    expect(row("02")).toHaveTextContent("No run yetNot checked yet");
  });

  it("filters by queue and policy, in the address, and keeps the open case", async () => {
    const router = open(`/cases?case=${id("05")}`);
    await screen.findByRole("table");
    await userEvent.click(queue(/^Awaiting review/));
    await screen.findByText("2 cases shown");
    expect(await shownCases()).toEqual([id("04"), id("08")]);
    expect(queue(/^Awaiting review/)).toHaveAttribute("aria-current", "true");
    expect(queue(/^All cases/)).not.toHaveAttribute("aria-current");

    await userEvent.selectOptions(
      screen.getByRole("combobox", { name: "Policy family" }),
      "fictional-policy-imaging",
    );
    await screen.findByText("1 case shown");
    expect(await shownCases()).toEqual([id("08")]);
    // The totals follow the policy, so each one is what its queue would show.
    expect(queueNames()).toContain("All cases 3");
    expect(Object.fromEntries(new URLSearchParams(router.state.location.search))).toEqual({
      case: id("05"),
      queue: "awaiting_review",
      policy: "fictional-policy-imaging",
    });

    await userEvent.click(screen.getByRole("link", { name: id("08") }));
    expect(router.state.location.search).toContain("queue=awaiting_review");
    expect(await shownCases()).toEqual([id("08")]);
  });

  it("explains an empty result and clears the filters", async () => {
    open("/cases?queue=closed&policy=fictional-policy-device");
    expect(await screen.findByText("No case matches these filters.")).toBeInTheDocument();
    expect(screen.getByRole("combobox")).toHaveValue("fictional-policy-device");
    await userEvent.click(screen.getByRole("link", { name: "Clear filters" }));
    expect(await shownCases()).toHaveLength(8);
    expect(screen.getByRole("combobox")).toHaveValue("");
  });

  it("ignores an unknown queue and keeps an unknown policy visible", async () => {
    open("/cases?queue=urgent&policy=other");
    expect(await screen.findByText("No case matches these filters.")).toBeInTheDocument();
    expect(queue(/^All cases/)).toHaveAttribute("aria-current", "true");
    expect(screen.getByRole("combobox")).toHaveValue("other");
  });

  it.each([
    [503, 1],
    [401, 0],
  ])("after a refresh answered with %i, shows no count and %i table(s)", async (status, tables) => {
    const { client } = open("/cases");
    await screen.findByRole("table");
    server.use(http.get("*/v1/cases", () => problem(status, "Title", "Detail")));
    await act(() => client.invalidateQueries());
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.queryAllByRole("table")).toHaveLength(tables);
    expect(queue(/^All cases/)).toHaveTextContent(/^All cases\s*$/);
    expect(screen.queryByText("8 cases shown")).not.toBeInTheDocument();
  });
});

describe("a list with more than one page", () => {
  const LAST = "case_syn_fixture_02";
  /** The first page has every case but the last one. The second repeats one that moved. */
  async function servePages() {
    const all = await cases.list();
    const asked: (string | null)[] = [];
    server.use(
      http.get("*/v1/cases", ({ request }) => {
        const after = new URL(request.url).searchParams.get("after");
        asked.push(after);
        const items = after ? all.items.slice(-2) : all.items.slice(0, -1);
        const body: CasePage = {
          ...all,
          items,
          count: items.length,
          next_after: after ? null : "next page",
        };
        return HttpResponse.json(body);
      }),
    );
    return asked;
  }

  it("says how many are left, and adds the next page without repeating a case", async () => {
    const asked = await servePages();
    open("/cases");
    expect(await screen.findByText("7 of 8 cases shown")).toBeInTheDocument();
    expect(await shownCases()).not.toContain(LAST);
    await userEvent.click(screen.getByRole("button", { name: "Show more cases" }));
    const status = await screen.findByText("8 cases shown");
    expect(await shownCases()).toHaveLength(8);
    expect(asked).toEqual([null, "next page"]);
    expect(screen.queryByRole("button", { name: "Show more cases" })).not.toBeInTheDocument();
    // The button is gone, so the focus must not fall to the top of the page.
    await vi.waitFor(() => {
      expect(status).toHaveFocus();
    });
  });

  it("keeps the first page when the next one fails", async () => {
    await servePages();
    open("/cases");
    await screen.findByText("7 of 8 cases shown");
    server.use(http.get("*/v1/cases", () => problem(503, "Title", "Detail")));
    await userEvent.click(screen.getByRole("button", { name: "Show more cases" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(await shownCases()).toHaveLength(7);
    expect(screen.queryByText(/cases shown/)).not.toBeInTheDocument();
  });
});

describe("case progress", () => {
  it("shows status and requirements in the details", async () => {
    open(`/cases?case=${id("01")}`);
    const progress = await screen.findByRole("region", { name: "Progress" });
    expect(await within(progress).findByText("Awaiting review")).toBeInTheDocument();
    expect(progress).toHaveTextContent(
      "4 of 6 present1 missing, 1 contradictoryPatient documents3",
    );
  });

  it("opens the review of the draft, and says when there is none", async () => {
    const router = open(`/cases?case=${id("08")}`);
    const link = await screen.findByRole("link", { name: "Open evidence review" });
    expect(link).toHaveAttribute("href", `/cases/${id("08")}/evidence?run=run_syn_fixture_case_08`);
    await act(() => router.navigate(`/cases?case=${id("02")}`));
    expect(await screen.findByText("No draft to review yet.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Open evidence review" })).not.toBeInTheDocument();
  });

  it("moves the case to another queue when its run is accepted", async () => {
    open(`/cases?case=${id("02")}`);
    await screen.findByRole("table");
    expect(row("02")).toHaveTextContent("No run yet");
    await userEvent.click(await screen.findByRole("button", { name: "Start run" }));
    await userEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", { name: "Start run" }),
    );
    await screen.findByRole("region", { name: "Run accepted" });
    await vi.waitFor(() => {
      expect(row("02")).toHaveTextContent("Queued");
      expect(queueNames()).toEqual(expect.arrayContaining(["Needs a run 1", "Running 3"]));
    });
    expect(
      within(screen.getByRole("region", { name: "Progress" })).getByText("Queued"),
    ).toBeInTheDocument();
  });
});

describe("from a case to its run and back", () => {
  const statuses = new Map<string, RunStatus>();
  let fixtures: ReturnType<typeof createRunFixtures>;

  beforeEach(() => {
    statuses.clear();
    fixtures = createRunFixtures({ onCancelled: (runId, status) => statuses.set(runId, status) });
    server.resetHandlers(
      ...createWorklistHandlers(statuses, fixtures.accept),
      ...fixtures.handlers,
    );
  });

  const openAll = (path: string, desktop = true) =>
    openApp(path, {
      cases,
      runs: withoutStream(createRunsApi("http://api.test")),
      fixture: true,
      desktop,
    });
  const start = async () => {
    await userEvent.click(await screen.findByRole("button", { name: "Start run" }));
    await userEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Start run" }),
    );
  };

  it("links the latest run, and nothing for a case without one", async () => {
    const router = openAll(`/cases?case=${id("06")}`);
    expect(await screen.findByRole("link", { name: "Open live execution" })).toHaveAttribute(
      "href",
      "/ai-lab/runs/run_syn_fixture_case_06",
    );
    // A run has records to show also without a draft.
    expect(screen.getByRole("link", { name: "Open evidence map" })).toHaveAttribute(
      "href",
      `/knowledge/evidence/${id("06")}?run=run_syn_fixture_case_06`,
    );
    expect(screen.getByRole("link", { name: "Open permissions and audit" })).toHaveAttribute(
      "href",
      "/governance/permissions?run=run_syn_fixture_case_06",
    );
    await act(() => router.navigate(`/cases?case=${id("02")}`));
    expect(await screen.findByText("No draft to review yet.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Open live execution" })).not.toBeInTheDocument();
  });

  it.each([true, false])("goes to the accepted run, desktop %s", async (desktop) => {
    const router = openAll(`/cases?case=${id("02")}`, desktop);
    await start();
    expect(await screen.findByRole("heading", { name: "Live execution" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/ai-lab/runs/run_syn_fixture_1");
    await vi.waitFor(() => {
      expect(screen.getByRole("main")).toHaveFocus();
    });
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();

    // Going back shows the accepted run and does not navigate again.
    await act(() => router.navigate(-1));
    const run = await screen.findByRole("region", { name: "Run accepted" });
    expect(run).toHaveTextContent("The live execution has the current one.");
    expect(router.state.location.pathname).toBe("/cases");
  });

  it("stays on the case when the dialog was closed before the answer", async () => {
    let release: () => void = () => undefined;
    const wait = new Promise<void>((resolve) => {
      release = resolve;
    });
    server.use(http.post("*/v1/cases/:caseId/runs", () => wait));
    const router = openAll(`/cases?case=${id("02")}`);
    await start();
    await userEvent.click(await screen.findByRole("button", { name: "Close" }));
    release();
    expect(await screen.findByRole("region", { name: "Run accepted" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/cases");
  });

  it("offers another run after the accepted one was cancelled", async () => {
    const router = openAll(`/cases?case=${id("02")}`);
    await start();
    await screen.findByRole("heading", { name: "Live execution" });
    await createRunsApi("http://api.test").cancel("run_syn_fixture_1", "key");
    fixtures.finishCancel("run_syn_fixture_1");
    await act(() => router.navigate(-1));
    const progress = await screen.findByRole("region", { name: "Progress" });
    expect(await within(progress).findByText("Cancelled")).toBeInTheDocument();
    await start();
    // A new key, so it is a second run and not the answer about the first.
    await vi.waitFor(() => {
      expect(router.state.location.pathname).toBe("/ai-lab/runs/run_syn_fixture_2");
    });
  });
});
