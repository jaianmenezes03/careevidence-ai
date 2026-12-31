import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { openApp } from "../../app/testing";
import { fixtureDraft } from "../../fixtures/drafts";
import { createEvidenceGraph } from "../../fixtures/evidenceGraph";
import MapGraph from "./MapGraph";
import { listRelations } from "./relations";

const graph = createEvidenceGraph(fixtureDraft);
const address = "/knowledge/evidence/case_syn_fixture_01?run=run_syn_fixture_review";

beforeEach(() => {
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
  // jsdom has no layout, so nothing ever changes its size.
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe = () => undefined;
      unobserve = () => undefined;
      disconnect = () => undefined;
    },
  );
  // Nor can it measure the text on a line.
  Object.assign(SVGElement.prototype, { getBBox: () => ({ x: 0, y: 0, width: 0, height: 0 }) });
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const open = (path: string, desktop = true) =>
  openApp(path, {
    evidenceGraph: { get: () => Promise.resolve(graph) },
    fixture: true,
    desktop,
  });

it("has a button for each record, and says every relation", async () => {
  const onSelect = vi.fn();
  render(
    <MapGraph
      nodes={graph.nodes}
      relations={listRelations(graph)}
      selectedId={undefined}
      onSelect={onSelect}
    />,
  );
  const canvas = within(screen.getByRole("application", { name: "Evidence graph" }));
  expect(canvas.getAllByRole("button")).toHaveLength(graph.nodes.length);
  expect(
    canvas.getByLabelText(
      "Requirement signed-referral cites Citation “Referral signed on Jan 5, 2026”",
    ),
  ).toBeInTheDocument();
  const button = canvas.getByRole("button", { name: "Requirement dated-report Missing" });
  // The library needs a real mouse event, so e2e/map.spec.ts has the click.
  expect(button.closest(".react-flow__node")).toHaveStyle({ pointerEvents: "all" });
  button.focus();
  await userEvent.keyboard("{Enter}");
  expect(onSelect).toHaveBeenCalledWith("requirement:dated-report", expect.any(HTMLElement));
  expect(screen.getByText(/A dashed line/)).toBeInTheDocument();
  expect(screen.queryByText(/A red line/)).not.toBeInTheDocument();
});

it("starts with the graph on a wide screen, and keeps the record when the view changes", async () => {
  const router = open(address);
  (await screen.findByRole("button", { name: "Requirement dated-report Missing" })).focus();
  await userEvent.keyboard("{Enter}");
  expect(screen.getByText("No citation in this draft.")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("tab", { name: "Table" }));
  expect(screen.getByRole("table")).toBeInTheDocument();
  expect(router.state.location.search).toContain("record=requirement%3Adated-report&view=table");
  expect(screen.getByText("No citation in this draft.")).toBeInTheDocument();
});

it("starts with the table on a phone", async () => {
  open(address, false);
  expect(await screen.findByRole("table")).toBeInTheDocument();
  expect(screen.queryByRole("application")).not.toBeInTheDocument();
});

it("draws only the records of the filter", async () => {
  open(`${address}&status=MISSING`);
  const canvas = within(await screen.findByRole("application"));
  expect(canvas.getAllByRole("button").map((button) => button.textContent.trim())).toEqual([
    "Request sr_syn_fixture_01",
    "Requirement dated-report Missing",
  ]);
});
