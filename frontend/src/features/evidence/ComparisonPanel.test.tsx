import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";

import { createEvidenceApi, type EvidenceApi } from "../../api/evidence";
import { createDraftsApi, type DraftsApi } from "../../api/proposed/drafts";
import { anyEvidenceSchema } from "../../api/proposed/recordEvidence";
import { openApp } from "../../app/testing";
import { createDraftHandlers, fixtureDraft } from "../../fixtures/drafts";
import { problem } from "../../fixtures/handlers";

// jsdom cannot draw a document.
vi.mock("./pdfDocument", () => ({
  openPdf: () => ({ promise: new Promise(() => undefined), close: () => undefined }),
}));

const server = setupServer(...createDraftHandlers());
let drafts: DraftsApi;
let evidence: EvidenceApi;
const review = `/cases/case_syn_fixture_01/evidence?run=${fixtureDraft.run_id}`;
const conflict = `${review}&requirement=service-date`;
const FORM = "ev_syn_fixture_date_form";
const FIRST_FORM = "ev_syn_fixture_date_form_v1";
const RECORD = "ev_syn_fixture_date_record";
const compare = (...ids: string[]) => ids.map((id) => `&compare=${id}`).join("");

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
  drafts = createDraftsApi("http://api.test");
  evidence = createEvidenceApi("http://api.test", { schema: anyEvidenceSchema });
});
beforeEach(() => {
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

const open = (path: string, desktop = true) =>
  openApp(path, { drafts, evidence, fixture: true, desktop });
const table = () => screen.findByRole("table", { name: "Compared sources" });
/** The two values under a label. */
const values = async (label: string) => {
  const row = within(await table())
    .getByRole("rowheader", { name: label })
    .closest("tr");
  return [...(row?.nextElementSibling?.children ?? [])].map((cell) => cell.textContent);
};

it("shows two sources side by side with their exact excerpts and dates", async () => {
  const router = open(conflict);
  const button = await screen.findByRole("button", { name: "Compare sources" });
  await userEvent.click(button);
  expect(await values("Exact excerpt")).toEqual(["Jan 12, 2026", "2026-01-21"]);
  expect(await values("Effective date")).toEqual(["Jan 9, 2026, 12:00 AM UTC", "Not stated"]);
  expect(await values("Recorded")).toEqual([
    "Jan 9, 2026, 2:30 PM UTC",
    "Jan 6, 2026, 8:15 AM UTC",
  ]);
  expect(screen.getByText("These are two different sources.")).toBeInTheDocument();
  expect(screen.getByText(/does not say which source is right/)).toBeInTheDocument();
  expect(button).toHaveAttribute("aria-pressed", "true");
  expect(router.state.location.search).toContain(compare(FORM, RECORD));
});

it("compares two versions of the same source", async () => {
  open(conflict + compare(FORM, RECORD));
  await table();
  await userEvent.selectOptions(
    screen.getByLabelText("Second source"),
    "3. Referral form, version v1",
  );
  expect(await values("Version")).toEqual(["v2, replaces v1", "v1"]);
  expect(await values("Exact excerpt")).toEqual(["Jan 12, 2026", "Jan 21, 2026"]);
  expect(screen.getByText("These are two versions of the same source.")).toBeInTheDocument();
  // The same citation cannot be on both sides.
  expect(within(screen.getByLabelText("First source")).getAllByRole("option")).toHaveLength(2);
});

it("opens one side in its document and moves the focus there", async () => {
  const router = open(conflict + compare(FORM, FIRST_FORM));
  await table();
  await userEvent.click(
    screen.getByRole("button", { name: "Show in document: Referral form, version v1" }),
  );
  expect(await screen.findByRole("heading", { name: "Source" })).toHaveFocus();
  expect(router.state.location.search).toContain(`citation=${FIRST_FORM}`);
  expect(router.state.location.search).not.toContain("compare");
});

it("shows no half comparison when one side cannot be read", async () => {
  server.use(
    http.get("*/v1/evidence/:id", ({ params }) =>
      params.id === RECORD ? problem(404, "Title", "Internal") : undefined,
    ),
  );
  open(review + compare(FORM, RECORD));
  const area = await screen.findByRole("region", { name: "Compare sources" });
  expect(await within(area).findByText("Unverified citation")).toBeInTheDocument();
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
  expect(screen.queryByText("Internal")).not.toBeInTheDocument();
});

it.each([
  ["evidence of another case", compare(FORM, "ev_of_another_case")],
  ["citations of two requirements", compare(FORM, "ev_syn_fixture_coverage")],
  ["the same citation twice", compare(FORM, FORM)],
  ["only one citation", compare(FORM)],
])("does not compare %s", async (_name, search) => {
  open(review + search);
  expect(await screen.findByText(/Choose a citation/)).toBeInTheDocument();
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
});

it("offers no comparison for a single citation", async () => {
  open(`${review}&requirement=signed-referral`);
  await screen.findByRole("list", { name: "Citations" });
  expect(screen.queryByRole("button", { name: "Compare sources" })).not.toBeInTheDocument();
});

it("uses a drawer on a narrow screen and returns the focus", async () => {
  const router = open(conflict, false);
  const button = await screen.findByRole("button", { name: "Compare sources" });
  await userEvent.click(button);
  await screen.findByRole("dialog", { name: "Compare sources" });
  await table();
  await userEvent.keyboard("{Escape}");
  await vi.waitFor(() => {
    expect(button).toHaveFocus();
  });
  expect(router.state.location.search).not.toContain("compare");
});
