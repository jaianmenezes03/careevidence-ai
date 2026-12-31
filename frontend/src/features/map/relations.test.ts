// @vitest-environment node
import { expect, it } from "vitest";

import { createEvidenceGraph } from "../../fixtures/evidenceGraph";
import { fixtureDraft } from "../../fixtures/drafts";
import { filterRelations, listRelations, type RelationFilter } from "./relations";

const relations = listRelations(createEvidenceGraph(fixtureDraft));
const shown = (filter: RelationFilter) =>
  filterRelations(relations, filter).map(({ edge }) => edge.edge_id);

it("keeps every link of the server, in its order", () => {
  const graph = createEvidenceGraph(fixtureDraft);
  expect(relations.map(({ edge }) => edge)).toEqual(graph.edges);
  expect(shown({})).toHaveLength(graph.edges.length);
});

it("shows one kind of relation", () => {
  expect(shown({ kind: "replaces" })).toEqual(["replaces:source:doc_syn_fixture_form:v2"]);
});

it("shows only the requirement when nothing is cited", () => {
  expect(shown({ status: "MISSING" })).toEqual(["requires:dated-report"]);
});

it("follows the citations of a status to their sources, and never to another requirement", () => {
  const ids = shown({ status: "CONTRADICTORY" });
  // The same numbers as in e2e/map.spec.ts.
  expect([ids.length, relations.length]).toEqual([10, 23]);
  expect(ids.filter((id) => id.startsWith("requires:"))).toEqual(["requires:service-date"]);
  expect(ids.filter((id) => id.startsWith("cites:"))).toHaveLength(3);
  expect(ids).toContain("replaces:source:doc_syn_fixture_form:v2");
  expect(ids).not.toContain("quoted:ev_syn_fixture_signature");
});

it("joins both filters, and ends when sources replace each other", () => {
  expect(shown({ status: "CONTRADICTORY", kind: "requires" })).toEqual(["requires:service-date"]);
  const back = relations.flatMap(({ edge, from, to }) =>
    edge.kind === "replaces"
      ? [{ edge: { ...edge, edge_id: "back", from: edge.to, to: edge.from }, from: to, to: from }]
      : [],
  );
  expect(back).toHaveLength(1);
  const all = filterRelations([...relations, ...back], { status: "CONTRADICTORY" });
  expect(all.map(({ edge }) => edge.edge_id)).toContain("back");
});
