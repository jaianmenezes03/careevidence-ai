// @vitest-environment node
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, expect, it } from "vitest";

import {
  createEvidenceGraphApi,
  type EvidenceGraph,
  type EvidenceGraphApi,
} from "../api/evidenceGraph";
import { allDrafts, fixtureDraft } from "./drafts";
import { createEvidenceGraph, createEvidenceGraphHandlers } from "./evidenceGraph";

const server = setupServer(...createEvidenceGraphHandlers());
let api: EvidenceGraphApi;

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
  api = createEvidenceGraphApi("http://api.test");
});
afterEach(() => {
  server.resetHandlers();
});
afterAll(() => {
  server.close();
});

const graph = createEvidenceGraph(fixtureDraft);
const answer = (body: EvidenceGraph) => {
  server.use(http.get("*/v1/runs/:runId/evidence-graph", () => HttpResponse.json(body)));
  return api.get(fixtureDraft.case_id, fixtureDraft.run_id);
};

it.each(allDrafts)("has the requirements and citations of the draft $run_id", async (draft) => {
  const { nodes, edges } = await api.get(draft.case_id, draft.run_id);
  const cited = draft.requirements.map(({ requirement_id: id, status, evidence_ids }) => ({
    id,
    status,
    evidence: edges
      .filter((edge) => edge.kind === "cites" && edge.from === `requirement:${id}`)
      .map((edge) => edge.to)
      .sort(),
    expected: [...evidence_ids].sort(),
  }));
  for (const { evidence, expected } of cited) expect(evidence).toEqual(expected);
  expect(
    nodes.flatMap((node) =>
      node.kind === "requirement" ? [[node.requirement_id, node.status]] : [],
    ),
  ).toEqual(cited.map(({ id, status }) => [id, status]));
});

it("has a map for a run without a draft, and none for an unknown run", async () => {
  const run = { run_id: "run_syn_fixture_case_03", case_id: "case_syn_fixture_03" };
  server.use(
    ...createEvidenceGraphHandlers(undefined, (id) => (id === run.run_id ? run : undefined)),
  );
  const { draft_revision, nodes } = await api.get(run.case_id, run.run_id);
  expect(draft_revision).toBe(0);
  expect(nodes.map(({ kind }) => kind)).toEqual(["request", "source", "source"]);
  await expect(api.get(run.case_id, "run_other")).rejects.toMatchObject({ kind: "not-found" });
});

it("refuses the graph of another case or run", async () => {
  await expect(api.get("case_syn_fixture_02", fixtureDraft.run_id)).rejects.toMatchObject({
    kind: "not-found",
  });
  await expect(answer({ ...graph, run_id: "run_other" })).rejects.toMatchObject({
    kind: "not-found",
  });
});

it.each<[string, Partial<EvidenceGraph>]>([
  [
    "a link to an unknown record",
    { edges: [{ edge_id: "e", kind: "requires", from: "request:case_syn_fixture_01", to: "x" }] },
  ],
  [
    "a link between the wrong kinds of record",
    {
      edges: [
        {
          edge_id: "e",
          kind: "requires",
          from: "requirement:referral-form",
          to: "requirement:signed-referral",
        },
      ],
    },
  ],
  ["a repeated record", { nodes: [...graph.nodes, ...graph.nodes.slice(0, 1)] }],
  ["a repeated link", { edges: [...graph.edges, ...graph.edges.slice(0, 1)] }],
])("refuses a graph with %s", async (_, change) => {
  await expect(answer({ ...graph, ...change })).rejects.toMatchObject({ kind: "contract" });
});
