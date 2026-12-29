import { onlineManager } from "@tanstack/react-query";
import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { type CasesApi, createCasesApi } from "../../api/cases";
import { openApp } from "../../app/testing";
import { fixtureCases } from "../../fixtures/cases";
import { createHandlers, problem } from "../../fixtures/handlers";

const server = setupServer(...createHandlers());
let cases: CasesApi;
const first = "case_syn_fixture_01";
const second = "case_syn_fixture_02";

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
  cases = createCasesApi("http://api.test");
});
beforeEach(() => {
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});
afterEach(() => {
  onlineManager.setOnline(true);
  server.resetHandlers();
  vi.restoreAllMocks();
});
afterAll(() => {
  server.close();
});

const open = (path: string, desktop = true) => openApp(path, { cases, desktop });
const findDetails = () => screen.findByRole("region", { name: "Case details" });

describe("case list", () => {
  it("shows a loading state and then every case the API returns", async () => {
    open("/cases");
    expect(screen.getByText("Loading the case list…")).toBeInTheDocument();
    const table = await screen.findByRole("table");
    expect(
      within(table)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(fixtureCases.map((item) => item.case_id));
    expect(within(table).getAllByText("Jan 15, 2026, 12:00 PM UTC")).toHaveLength(
      fixtureCases.length,
    );
    expect(screen.getByText("8 cases assigned to you")).toBeInTheDocument();
    expect(screen.queryByText("Loading the case list…")).not.toBeInTheDocument();
    // The live build has no queues, because the API does not provide them.
    expect(screen.queryByRole("navigation", { name: "Queues" })).not.toBeInTheDocument();
    expect(document.title).toBe("Evidence inbox | CareEvidence AI");
  });

  it("says when no case is assigned", async () => {
    server.use(http.get("*/v1/cases", () => HttpResponse.json({ items: [], count: 0 })));
    open("/cases");
    expect(await screen.findByText(/no cases are assigned/i)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("explains a failure, with its reference, and loads after a retry", async () => {
    server.use(http.get("*/v1/cases", () => problem(503, "Title", "Internal"), { once: true }));
    open("/cases");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The API is unavailable right now.");
    expect(alert).toHaveTextContent("Reference: req_fixture");
    expect(alert).not.toHaveTextContent("Internal");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("table")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("offers no retry when access is denied", async () => {
    server.use(http.get("*/v1/cases", () => problem(401, "Unauthorized", "Detail")));
    open("/cases");
    expect(await screen.findByRole("alert")).toHaveTextContent("You are not signed in");
    expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
  });

  it("says when the browser is offline", async () => {
    onlineManager.setOnline(false);
    open("/cases");
    expect(await screen.findByText(/you are offline/i)).toBeInTheDocument();
  });

  it.each([
    [503, true],
    [401, false],
  ])("after a refresh answered with %i, keeps the old data: %s", async (status, kept) => {
    const { client } = open("/cases");
    await screen.findByRole("table");
    server.use(http.get("*/v1/cases", () => problem(status, "Title", "Detail")));
    await act(() => client.invalidateQueries());
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.queryAllByRole("table")).toHaveLength(kept ? 1 : 0);
    expect(screen.queryAllByText("May be outdated")).toHaveLength(kept ? 1 : 0);
  });
});

describe("case details", () => {
  it("open beside the list and follow the address", async () => {
    const router = open("/cases");
    expect(await findDetails()).toHaveTextContent("Select a case");
    await userEvent.click(await screen.findByRole("link", { name: second }));
    expect(router.state.location.search).toBe(`?case=${second}`);
    const details = within(await findDetails());
    expect(await details.findByText("patient_syn_fixture_02")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: second })).toHaveAttribute("aria-current", "true");
    expect(details.getByRole("link", { name: "Open evidence review" })).toHaveAttribute(
      "href",
      `/cases/${second}/evidence`,
    );
    await act(() => router.navigate(-1));
    expect(await findDetails()).toHaveTextContent("Select a case");
  });

  it("open from a link, and keep the list when that case is not accessible", async () => {
    open("/cases?case=case_of_someone_else");
    const alert = await within(await findDetails()).findByRole("alert");
    expect(alert).toHaveTextContent("It does not exist, or you do not have access to it.");
    expect(await screen.findByRole("table")).toBeInTheDocument();
  });

  it("use a drawer on a narrow screen and return the focus to the case", async () => {
    const router = open("/cases", false);
    const link = await screen.findByRole("link", { name: first });
    await userEvent.click(link);
    const drawer = await screen.findByRole("dialog", { name: "Case details" });
    expect(drawer).toHaveAccessibleDescription(first);
    expect(await within(drawer).findByText("sr_syn_fixture_01")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(router.state.location.search).toBe("");
    await vi.waitFor(() => {
      expect(link).toHaveFocus();
    });
  });

  it("move the focus to the title when the closed case is not in the list", async () => {
    open("/cases?case=unknown", false);
    await screen.findByRole("dialog");
    await userEvent.keyboard("{Escape}");
    await vi.waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
    });
  });
});
