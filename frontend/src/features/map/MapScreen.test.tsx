import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { EvidenceGraph, EvidenceGraphApi } from "../../api/evidenceGraph";
import { ApiError } from "../../api/errors";
import { openApp } from "../../app/testing";
import { fixtureDraft } from "../../fixtures/drafts";
import { createEvidenceGraph, createGraphWithoutDraft } from "../../fixtures/evidenceGraph";

const base = "/knowledge/evidence/case_syn_fixture_01";
const address = `${base}?run=run_syn_fixture_review&view=table`;
const graph = createEvidenceGraph(fixtureDraft);

beforeEach(() => {
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});
afterEach(() => {
  vi.restoreAllMocks();
});

function open(path: string, { data = graph, desktop = true } = {}) {
  const evidenceGraph: EvidenceGraphApi = { get: () => Promise.resolve<EvidenceGraph>(data) };
  return openApp(path, { evidenceGraph, desktop });
}
const table = async () => within(await screen.findByRole("table"));
const rows = async () => (await table()).getAllByRole("row").slice(1);
const details = () => within(screen.getByRole("region", { name: "Record" }));

it("asks for a run", () => {
  open(base);
  expect(screen.getByText("No run selected")).toBeInTheDocument();
});

it("shows every relation, also of a requirement that cites nothing", async () => {
  open(address);
  expect(await rows()).toHaveLength(graph.edges.length);
  expect(screen.getByRole("status")).toHaveTextContent(
    `${String(graph.edges.length)} of ${String(graph.edges.length)} relations, between ${String(graph.nodes.length)} records`,
  );
  await userEvent.click((await table()).getByRole("button", { name: "Requirement dated-report" }));
  expect(details().getByText("No citation in this draft.")).toBeInTheDocument();
  // Two regions with one name could not be told apart.
  expect(screen.getAllByRole("region", { name: "Relations" })).toHaveLength(1);
  expect(document.title).toBe("Evidence map | CareEvidence AI");
});

it("filters in the address, and ignores a value that does not exist", async () => {
  const router = open(`${address}&relation=invented&status=MISSING`);
  expect(await rows()).toHaveLength(1);
  await userEvent.selectOptions(screen.getByLabelText("Requirement status"), "Every status");
  await userEvent.selectOptions(screen.getByLabelText("Relation"), "replaces");
  expect(router.state.location.search).toBe(
    "?run=run_syn_fixture_review&view=table&relation=replaces",
  );
  expect(await rows()).toHaveLength(1);
  expect((await rows())[0]).toHaveTextContent(
    "Document Referral form, version v2replacesDocument Referral form, version v1",
  );
});

it("says that no relation is left", async () => {
  open(`${address}&status=UNVERIFIED`);
  expect(await screen.findByText(/^0 of/)).toBeInTheDocument();
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
});

it("opens a citation from a link, and leads to its exact place in the review", async () => {
  open(`${address}&record=ev_syn_fixture_signature`);
  expect(
    await screen.findByRole("link", { name: "Open the citation of signed-referral" }),
  ).toHaveAttribute(
    "href",
    "/cases/case_syn_fixture_01/evidence?run=run_syn_fixture_review&requirement=signed-referral&citation=ev_syn_fixture_signature",
  );
});

it("moves from a record to its neighbor with the keyboard", async () => {
  const router = open(`${address}&record=ev_syn_fixture_signature`);
  await table();
  details().getByRole("button", { name: "Document Referral form, version v2" }).focus();
  await userEvent.keyboard("{Enter}");
  expect(screen.getByRole("heading", { name: "Record" })).toHaveFocus();
  expect(router.state.location.search).toContain("record=source%3Adoc_syn_fixture_form%3Av2");
  expect(details().getByText("Jan 9, 2026, 2:30 PM UTC")).toBeInTheDocument();
});

it("never calls a link to a person a signature, and says that the record is not in the case", async () => {
  open(`${address}&record=source:practitioner`);
  await table();
  expect(details().getByText(/it is not in this case/)).toBeInTheDocument();
  expect(details().getByText("(document_practitioner)")).toBeInTheDocument();
  expect(details().queryByText(/sign/i)).not.toBeInTheDocument();
});

it("shows a record that has no relation", async () => {
  open(address, {
    data: {
      ...graph,
      nodes: [
        ...graph.nodes,
        { kind: "requirement", node_id: "alone", requirement_id: "alone", status: "UNVERIFIED" },
      ],
    },
  });
  const list = await screen.findByRole("list", { name: "Records without a relation" });
  expect(within(list).getAllByRole("button")).toHaveLength(1);
});

it("opens the record in a drawer on a narrow screen, and gives the focus back", async () => {
  open(address, { desktop: false });
  const button = (await table()).getByRole("button", { name: "Requirement dated-report" });
  // The other record is beside the first one, not out of sight.
  expect((await table()).getAllByRole("columnheader")).toHaveLength(2);
  expect((await rows())[0]).toHaveTextContent(
    "Request sr_syn_fixture_01requiresRequirement referral-form",
  );
  await userEvent.click(button);
  expect(screen.getByRole("dialog", { name: "Record" })).toBeInTheDocument();
  await userEvent.keyboard("{Escape}");
  await waitFor(() => {
    expect(button).toHaveFocus();
  });
});

it("says that a run without a draft has no requirements yet, and not that one is missing", async () => {
  open(address, { data: createGraphWithoutDraft(graph) });
  expect(await rows()).toHaveLength(1);
  // The reference of the record has its version, so the name does not repeat it.
  expect((await rows())[0]).toHaveTextContent(
    "FHIR record ServiceRequest/sr_syn_fixture_01/_history/1is linked to",
  );
  expect(screen.getByText("No draft yet")).toBeInTheDocument();
  expect(screen.getByText(/nothing here says that one is missing/)).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: /Open revision/ })).not.toBeInTheDocument();
});

it("hides the map when the access ends", async () => {
  const get = vi.fn().mockResolvedValueOnce(graph).mockRejectedValue(new ApiError("not-found"));
  const { client } = openApp(address, { evidenceGraph: { get } });
  await table();
  await client.invalidateQueries();
  expect(await screen.findByText("No access")).toBeInTheDocument();
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
});
