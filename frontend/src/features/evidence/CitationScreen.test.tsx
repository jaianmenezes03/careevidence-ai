import { screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { ApiError } from "../../api/errors";
import type { Evidence, EvidenceApi } from "../../api/evidence";
import { openApp } from "../../app/testing";
import { openPdf } from "./pdfDocument";

// jsdom cannot draw a document.
vi.mock("./pdfDocument", () => ({ openPdf: vi.fn() }));

const cited: Evidence = {
  evidence_id: "ev_syn_1",
  source_id: "labdoc_syn_1",
  source_title: null,
  source_version: "v1",
  source_sha256: "0".repeat(64),
  quote: "74.51",
  recorded_at: "2026-03-01T00:00:00Z",
  effective_at: null,
  supersedes: null,
  locator: { kind: "page", page: 1, box: [0.1, 0.2, 0.3, 0.4], cell: [1, 1], span: [0, 5] },
};
const get = vi.fn<EvidenceApi["get"]>();
const getContent = vi.fn<EvidenceApi["getContent"]>();
/** As in the live build: no fixtures and no draft. */
const open = () => openApp("/evidence/ev_syn_1", { evidence: { get, getContent } });

beforeEach(() => {
  vi.resetAllMocks();
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
  get.mockResolvedValue(cited);
  getContent.mockResolvedValue(new ArrayBuffer(4));
  vi.mocked(openPdf).mockReturnValue({
    promise: Promise.resolve({
      pageCount: 1,
      renderPage: () =>
        Promise.resolve({ canvas: document.createElement("canvas"), text: "Glucose 74.51" }),
    }),
    close: () => undefined,
  });
});

it("shows a citation and its document without a draft, named by the ID of the source", async () => {
  open();
  const excerpt = await screen.findByRole("region", { name: "Exact excerpt" });
  expect(within(excerpt).getByText("“74.51”")).toBeInTheDocument();
  expect(within(excerpt).getByText("labdoc_syn_1")).toBeInTheDocument();
  expect(within(excerpt).getByText("Page 1, row 2, column 2")).toBeInTheDocument();
  expect(await screen.findByRole("region", { name: "Page 1 of labdoc_syn_1" })).toBeInTheDocument();
  expect(await screen.findByTestId("cited-place")).toBeInTheDocument();
  expect(getContent).toHaveBeenCalledWith("labdoc_syn_1", "v1", null, expect.anything());
  expect(get).toHaveBeenCalledWith("ev_syn_1", null, expect.anything());
  expect(screen.getByText(/does not say which case/)).toBeInTheDocument();
  const breadcrumb = screen.getByRole("navigation", { name: "Breadcrumb" });
  expect(breadcrumb).toHaveTextContent("Casesev_syn_1Citation");
  expect(document.title).toBe("Citation | CareEvidence AI");
});

it("asks for no document when the citation is not accessible", async () => {
  get.mockRejectedValue(new ApiError("not-found", 404));
  open();
  expect(await screen.findByRole("alert")).toHaveTextContent("you do not have access to it");
  expect(screen.getByText("Unverified citation")).toBeInTheDocument();
  expect(getContent).not.toHaveBeenCalled();
});

it("downloads the document once, and hides it when the access ends", async () => {
  const { client } = open();
  await screen.findByTestId("cited-place");
  await client.refetchQueries({ stale: true });
  expect(get).toHaveBeenCalledTimes(2);
  expect(getContent).toHaveBeenCalledTimes(1);

  get.mockRejectedValue(new ApiError("not-found", 404));
  await client.refetchQueries({ stale: true });
  expect(await screen.findByRole("alert")).toHaveTextContent("you do not have access to it");
  expect(screen.queryByTestId("cited-place")).not.toBeInTheDocument();
  expect(screen.queryByText("“74.51”")).not.toBeInTheDocument();
});

it("shows a citation of a record without looking for a document", async () => {
  const locator = { kind: "fhir", reference: "Coverage/1/_history/2", json_pointer: "/status" };
  get.mockResolvedValue({ ...cited, recorded_at: null, locator } as Evidence);
  open();
  const excerpt = await screen.findByRole("region", { name: "Exact excerpt" });
  expect(within(excerpt).getByText("Coverage/1/_history/2, field /status")).toBeInTheDocument();
  expect(within(excerpt).getByText("Not stated")).toBeInTheDocument();
  expect(screen.getByText(/This source is a record, not a document/)).toBeInTheDocument();
  expect(getContent).not.toHaveBeenCalled();
});
