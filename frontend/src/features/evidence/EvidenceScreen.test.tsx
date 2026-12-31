import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";

import { createEvidenceApi, type EvidenceApi } from "../../api/evidence";
import { createDraftsApi, type DraftsApi } from "../../api/proposed/drafts";
import { anyEvidenceSchema } from "../../api/proposed/recordEvidence";
import { openApp } from "../../app/testing";
import { createDraftHandlers, fixtureDraft } from "../../fixtures/drafts";
import { problem } from "../../fixtures/handlers";

const server = setupServer(...createDraftHandlers());
let drafts: DraftsApi;
let evidence: EvidenceApi;
const base = "/cases/case_syn_fixture_01/evidence";
const address = `${base}?run=${fixtureDraft.run_id}`;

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

const open = (path: string) => openApp(path, { drafts, evidence, fixture: true });
const requirement = (name: RegExp) => screen.findByRole("button", { name });
const citations = async () =>
  within(await screen.findByRole("list", { name: "Citations" })).getAllByRole("listitem");

it("lists every requirement with its status, and counts with the total", async () => {
  open(address);
  const list = await screen.findByRole("list", { name: "Requirements" });
  expect(
    within(list)
      .getAllByRole("button")
      .map((button) => button.textContent),
  ).toEqual([
    "referral-formPresent",
    "signed-referralPresent",
    "dated-reportMissing",
    "service-dateContradictory",
    "coverage-recordPresent",
    "policy-revisionPresent",
  ]);
  expect(screen.getByText("4 of 6 present, 1 missing, 1 contradictory")).toBeInTheDocument();
  expect(screen.getByText(/human review required/)).toBeInTheDocument();
  expect(document.title).toBe("Evidence review | CareEvidence AI");
});

it("opens one requirement at a time, in the address", async () => {
  const router = open(address);
  const signed = await requirement(/^signed-referral/);
  expect(signed).toHaveAttribute("aria-expanded", "false");
  await userEvent.click(signed);
  expect(signed).toHaveAttribute("aria-expanded", "true");
  expect(router.state.location.search).toContain("requirement=signed-referral");
  expect(await screen.findByText("“Referral signed on Jan 5, 2026”")).toBeInTheDocument();
  expect(screen.getByText("Page 2")).toBeInTheDocument();
  expect(screen.getByText("doc_syn_fixture_form").parentElement).toHaveTextContent(
    "doc_syn_fixture_form, version v2",
  );

  await userEvent.click(await requirement(/^referral-form/));
  expect(signed).toHaveAttribute("aria-expanded", "false");
  await userEvent.click(await requirement(/^referral-form/));
  expect(router.state.location.search).toBe(`?run=${fixtureDraft.run_id}`);
});

it("shows both sides of a contradiction and what was not checked", async () => {
  open(`${address}&requirement=service-date`);
  const [form, record] = await citations();
  await vi.waitFor(() => {
    expect(form).toHaveTextContent("Page 1, row 4, column 2");
    expect(record).toHaveTextContent(
      "ServiceRequest/sr-syn-fixture-01/_history/1, field /occurrenceDateTime",
    );
  });
  expect(screen.getByText(/does not say which one is right/)).toBeInTheDocument();
  expect(screen.getByText("Supports the requirement").parentElement).toHaveTextContent(
    "Not checked",
  );
});

it("shows the policy revision and its date", async () => {
  open(`${address}&requirement=policy-revision`);
  expect(await screen.findByText(/revision r2, section “Required documents”/)).toHaveTextContent(
    "in force since Jan 1, 2026, 12:00 AM UTC",
  );
});

it("does not present a missing document as proof that it does not exist", async () => {
  open(`${address}&requirement=dated-report`);
  expect(await screen.findByText(/does not prove/)).toBeInTheDocument();
  expect(screen.getByText("This requirement has no citation.")).toBeInTheDocument();
});

it.each([404, 503])("marks a citation answered with %i as unverified", async (status) => {
  server.use(http.get("*/v1/evidence/:id", () => problem(status, "Title", "Internal")));
  open(`${address}&requirement=signed-referral`);
  expect(await screen.findByText("Unverified citation")).toBeInTheDocument();
  expect(screen.queryByText(/Referral signed on/)).not.toBeInTheDocument();
  expect(screen.queryByText("Internal")).not.toBeInTheDocument();
});

it("says No to a failed check", async () => {
  const requirements = fixtureDraft.requirements.map((item) => ({
    ...item,
    verification: item.verification && { ...item.verification, supported: false },
  }));
  server.use(
    http.get("*/v1/runs/:id/draft", () => HttpResponse.json({ ...fixtureDraft, requirements })),
  );
  open(`${address}&requirement=signed-referral`);
  expect((await screen.findByText("Supports the requirement")).parentElement).toHaveTextContent(
    "No",
  );
});

it.each([
  ["an unknown run", `${base}?run=unknown`],
  ["the draft of another case", address.replace("_01", "_02")],
])("gives the same answer for %s", async (_name, path) => {
  open(path);
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "It does not exist, or you do not have access to it.",
  );
  expect(screen.queryByRole("list", { name: "Requirements" })).not.toBeInTheDocument();
});

it("asks for a run when the address has none", async () => {
  open(base);
  expect(await screen.findByText("No run selected")).toBeInTheDocument();
});
