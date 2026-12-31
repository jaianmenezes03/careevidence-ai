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
import { openPdf, type PdfFile } from "./pdfDocument";

// jsdom cannot draw. The real PDF.js runs in src/fixtures/pdf.test.ts and in Playwright.
vi.mock("./pdfDocument", () => ({ openPdf: vi.fn() }));

const server = setupServer(...createDraftHandlers());
let drafts: DraftsApi;
let evidence: EvidenceApi;
const renderPage = vi.fn<PdfFile["renderPage"]>();
const close = vi.fn();
const review = `/cases/case_syn_fixture_01/evidence?run=${fixtureDraft.run_id}`;
const signature = `${review}&requirement=signed-referral&citation=ev_syn_fixture_signature`;

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
  drafts = createDraftsApi("http://api.test");
  evidence = createEvidenceApi("http://api.test", { schema: anyEvidenceSchema });
});
beforeEach(() => {
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
  renderPage.mockImplementation((pageNumber) =>
    Promise.resolve({
      canvas: document.createElement("canvas"),
      text: `Words of page ${String(pageNumber)}`,
    }),
  );
  vi.mocked(openPdf).mockImplementation(() => ({
    promise: Promise.resolve({ pageCount: 2, renderPage }),
    close,
  }));
});
afterEach(() => {
  server.resetHandlers();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});
afterAll(() => {
  server.close();
});

const open = (path: string, desktop = true) =>
  openApp(path, { drafts, evidence, fixture: true, desktop });
const button = (name: string) => screen.getByRole("button", { name });
const place = () => screen.findByTestId("cited-place");

it("opens the cited page of the exact version, with the place marked", async () => {
  const requested: string[] = [];
  server.events.on("request:start", ({ request }) => requested.push(new URL(request.url).pathname));
  open(`${review}&requirement=signed-referral`);
  await userEvent.click(await screen.findByRole("button", { name: "Show in document" }));
  const page = await screen.findByRole("region", { name: "Page 2 of Referral form" });
  expect(await within(page).findByText("Words of page 2")).toBeInTheDocument();
  expect(requested).toContain("/v1/documents/doc_syn_fixture_form/versions/v2/content");
  expect(button("Show in document")).toHaveAttribute("aria-pressed", "true");
  server.events.removeAllListeners();
});

/** The addresses of the citations and documents that the screen asked for. */
function watchReads() {
  const reads: URL[] = [];
  server.events.on("request:start", ({ request }) => {
    const url = new URL(request.url);
    if (/^\/v1\/(evidence|documents)\//.test(url.pathname)) reads.push(url);
  });
  return reads;
}

it.each([
  [
    "a citation and its document",
    signature,
    "/v1/documents/doc_syn_fixture_form/versions/v2/content",
  ],
  [
    "a comparison",
    `${review}&requirement=service-date&compare=ev_syn_fixture_date_form&compare=ev_syn_fixture_date_record`,
    "/v1/evidence/ev_syn_fixture_date_record",
  ],
])("names the run in every read of %s", async (_, address, expected) => {
  const reads = watchReads();
  open(address);
  await vi.waitFor(() => {
    expect(reads.map(({ pathname }) => pathname)).toContain(expected);
  });
  expect(new Set(reads.map(({ search }) => search))).toEqual(
    new Set([`?run_id=${fixtureDraft.run_id}`]),
  );
  server.events.removeAllListeners();
});

it("keeps the mark in place at any zoom, and only on the cited page", async () => {
  open(signature);
  const style = (await place()).getAttribute("style");
  expect(style).toMatch(/left: 11\.76/);
  await userEvent.click(button("Zoom in"));
  expect(await screen.findByText("Page 2 of 2, zoom 150%")).toBeInTheDocument();
  expect((await place()).getAttribute("style")).toBe(style);
  await userEvent.click(button("Fit width"));
  expect(await screen.findByText("Page 2 of 2, zoom 100%")).toBeInTheDocument();

  expect(button("Next page")).toHaveAttribute("aria-disabled", "true");
  await userEvent.click(button("Previous page"));
  expect(await screen.findByText("Words of page 1")).toBeInTheDocument();
  expect(screen.queryByTestId("cited-place")).not.toBeInTheDocument();
  await userEvent.click(button("Go to cited page"));
  expect(await place()).toBeInTheDocument();
});

it("shows no mark while the page is not drawn, or when it fails", async () => {
  renderPage.mockRejectedValue(new Error("broken page"));
  open(signature);
  expect(await screen.findByText("This page could not be shown.")).toBeInTheDocument();
  expect(screen.queryByTestId("cited-place")).not.toBeInTheDocument();
});

it("says when the document is not accessible, without its details", async () => {
  server.use(http.get("*/v1/documents/*", () => problem(404, "Title", "Internal")));
  open(signature);
  const area = await screen.findByRole("region", { name: "Source" });
  expect(await within(area).findByRole("alert")).toHaveTextContent("you do not have access to it");
  expect(screen.queryByText("Internal")).not.toBeInTheDocument();
  expect(openPdf).not.toHaveBeenCalled();
});

it("says when the file cannot be read", async () => {
  vi.mocked(openPdf).mockImplementation(() => ({
    promise: Promise.reject(new Error("not a PDF")),
    close,
  }));
  open(signature);
  expect(await screen.findByText("This document could not be shown.")).toBeInTheDocument();
});

it("does not trust a citation of a page that does not exist", async () => {
  vi.mocked(openPdf).mockReturnValue({
    promise: Promise.resolve({ pageCount: 1, renderPage }),
    close,
  });
  open(signature);
  expect(await screen.findByText(/The citation is unverified/)).toBeInTheDocument();
  expect(renderPage).not.toHaveBeenCalled();
});

it("opens no document for a record", async () => {
  open(`${review}&citation=ev_syn_fixture_coverage`);
  expect(await screen.findByText(/is a record, not a document/)).toBeInTheDocument();
});

it("ignores evidence that the draft does not cite", async () => {
  open(`${review}&citation=ev_of_another_case`);
  expect(await screen.findByText(/Choose a citation/)).toBeInTheDocument();
});

it("uses a drawer on a narrow screen, returns the focus and closes the file", async () => {
  const router = open(`${review}&requirement=signed-referral`, false);
  const show = await screen.findByRole("button", { name: "Show in document" });
  await userEvent.click(show);
  await screen.findByRole("dialog", { name: "Source" });
  await place();
  await userEvent.keyboard("{Escape}");
  await vi.waitFor(() => {
    expect(show).toHaveFocus();
  });
  expect(router.state.location.search).not.toContain("citation");
  expect(close).toHaveBeenCalled();
});
