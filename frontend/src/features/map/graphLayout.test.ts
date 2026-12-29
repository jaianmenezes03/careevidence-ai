// @vitest-environment node
import { expect, it } from "vitest";

import type { EvidenceGraph, GraphNode } from "../../api/proposed/evidenceGraph";
import { fixtureDraft } from "../../fixtures/drafts";
import { createEvidenceGraph } from "../../fixtures/evidenceGraph";
import { createEdges, createNodes } from "./graphElements";
import { isInSight, NODE_HEIGHT, NODE_WIDTH, placeNodes } from "./graphLayout";
import { listRelations } from "./relations";

const graph = createEvidenceGraph(fixtureDraft);
const place = ({ nodes, edges }: EvidenceGraph) =>
  placeNodes(nodes, listRelations({ ...graph, nodes, edges }));
const actions = { onSelect: () => undefined, onFocus: () => undefined };

it("draws the same records and relations as the table", () => {
  const relations = listRelations(graph);
  const nodes = createNodes(graph.nodes, relations, undefined, actions);
  expect(
    nodes
      .filter((node) => node.type === "record")
      .map((node) => node.id)
      .sort(),
  ).toEqual(graph.nodes.map((node) => node.node_id).sort());
  expect(
    createEdges(relations, undefined).map(({ id, source, target }) => [id, source, target]),
  ).toEqual(graph.edges.map(({ edge_id, from, to }) => [edge_id, from, to]));
});

it("puts each kind in its column, and the same graph always in the same places", () => {
  const placed = place(graph);
  const xOf = (kind: GraphNode["kind"]) => [
    ...new Set(placed.filter(({ node }) => node.kind === kind).map(({ x }) => x)),
  ];
  const kinds = (["request", "requirement", "evidence", "source"] as const).map(xOf);
  expect(kinds.map((xs) => xs.length)).toEqual([1, 1, 1, 1]);
  expect(kinds.flat()).toEqual([...kinds.flat()].sort((a, b) => a - b));
  expect(place(structuredClone(graph))).toEqual(placed);
});

it("keeps citations in the order of their requirements, whatever the order of the server", () => {
  const evidence = (value: EvidenceGraph) =>
    place(value).flatMap(({ node }) => (node.kind === "evidence" ? [node.evidence_id] : []));
  const first = evidence(graph)[0];
  const reversed = graph.nodes.filter((node) => node.kind === "evidence").reverse();
  const others = graph.nodes.filter((node) => node.kind !== "evidence");
  expect(evidence({ ...graph, nodes: [...others, ...reversed] })[0]).toBe(first);
});

it("never puts one record over another, with 200 of them", () => {
  const nodes = Array.from({ length: 200 }, (_, index): GraphNode => {
    const id = String(index);
    return index % 2
      ? { kind: "requirement", node_id: id, requirement_id: id, status: "PRESENT" }
      : { kind: "evidence", node_id: id, evidence_id: id, quote: id };
  });
  const placed = place({ ...graph, nodes, edges: [] });
  expect(placed).toHaveLength(200);
  for (const [index, a] of placed.entries()) {
    for (const b of placed.slice(index + 1)) {
      const apart = Math.abs(a.x - b.x) >= NODE_WIDTH || Math.abs(a.y - b.y) >= NODE_HEIGHT;
      expect(apart).toBe(true);
    }
  }
});

it("tells apart a citation that was not checked and one that does not support", () => {
  const relations = listRelations(graph).map((relation) =>
    relation.edge.edge_id === "cites:referral-form:ev_syn_fixture_form" &&
    relation.edge.kind === "cites"
      ? { ...relation, edge: { ...relation.edge, supported: false } }
      : relation,
  );
  const style = (id: string) => createEdges(relations, undefined).find((e) => e.id === id)?.style;
  expect(style("cites:referral-form:ev_syn_fixture_form")?.stroke).toBe("var(--color-danger)");
  expect(style("cites:service-date:ev_syn_fixture_date_form")).toHaveProperty("strokeDasharray");
  expect(style("cites:signed-referral:ev_syn_fixture_signature")).not.toHaveProperty(
    "strokeDasharray",
  );
});

it("knows when a box is out of the frame, with the zoom and the position of the view", () => {
  const frame = { width: 800, height: 600 };
  const node = { x: 400, y: 300 };
  expect(isInSight(node, { x: 0, y: 0, zoom: 1 }, frame)).toBe(true);
  expect(isInSight(node, { x: 0, y: 0, zoom: 1.5 }, frame)).toBe(false);
  expect(isInSight(node, { x: -200, y: -100, zoom: 1.5 }, frame)).toBe(true);
  expect(isInSight(node, { x: -401, y: 0, zoom: 1 }, frame)).toBe(false);
  expect(isInSight(node, { x: 0, y: -301, zoom: 1 }, frame)).toBe(false);
  expect(isInSight(node, { x: 0, y: 225, zoom: 1 }, frame)).toBe(false);
});
