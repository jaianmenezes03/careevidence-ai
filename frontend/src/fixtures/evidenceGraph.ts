import { http, HttpResponse } from "msw";

import type { Draft } from "../api/proposed/drafts";
import type { EvidenceGraph, GraphEdge, GraphNode } from "../api/evidenceGraph";
import type { Evidence } from "../api/evidence";
import { fixtureCases } from "./cases";
import { allDrafts, allEvidence } from "./drafts";
import { problem } from "./handlers";

const AS_OF = "2026-01-19T10:20:00Z";
const requestOf = (caseId: string) =>
  fixtureCases.find((item) => item.case_id === caseId)?.service_request_ref ?? "";
const sourceNodeId = (sourceId: string, version: string) => `source:${sourceId}:${version}`;

function sourceNode(evidence: Evidence): GraphNode {
  const { locator } = evidence;
  const [sourceType, reference] =
    locator.kind === "page"
      ? (["document", evidence.source_id] as const)
      : locator.kind === "fhir"
        ? (["fhir", locator.reference] as const)
        : (["policy", locator.policy_id] as const);
  return {
    kind: "source",
    node_id: sourceNodeId(evidence.source_id, evidence.source_version),
    source_type: sourceType,
    reference,
    title: evidence.source_title,
    in_case: true,
    version: evidence.source_version,
    recorded_at: evidence.recorded_at,
    effective_at: evidence.effective_at,
  };
}

const author: GraphNode = {
  kind: "source",
  node_id: "source:practitioner",
  source_type: "fhir",
  reference: "Practitioner/pr-syn-fixture-01",
  title: null,
  in_case: false,
  version: null,
  recorded_at: null,
  effective_at: null,
};

/** Links that the records state by themselves. Only the case of the longer draft has them. */
function recordLinks(nodes: Map<string, GraphNode>): GraphEdge[] {
  const form = sourceNodeId("doc_syn_fixture_form", "v2");
  if (!nodes.has(form)) return [];
  nodes.set(author.node_id, author);
  const request = sourceNodeId("doc_syn_fixture_request", "1");
  return [
    { to: author.node_id, relation: "document_practitioner" },
    { to: request, relation: "related_request" },
  ]
    .filter(({ to }) => nodes.has(to))
    .map((link) => ({ ...link, edge_id: `linked:${link.to}`, kind: "linked_to", from: form }));
}

/** What the server answers before the draft: the records, and the links that they state. */
export function createGraphWithoutDraft(run: { run_id: string; case_id: string }): EvidenceGraph {
  const reference = requestOf(run.case_id);
  const exact = `ServiceRequest/${reference}/_history/1`;
  const record: GraphNode = {
    kind: "source",
    node_id: `source:${reference}`,
    source_type: "fhir",
    reference: exact,
    title: null,
    in_case: true,
    version: "1",
    recorded_at: "2026-01-15T12:00:00Z",
    effective_at: null,
  };
  return {
    run_id: run.run_id,
    case_id: run.case_id,
    draft_revision: 0,
    as_of: AS_OF,
    nodes: [
      { kind: "request", node_id: `request:${run.case_id}`, reference: exact },
      record,
      author,
    ],
    edges: [
      {
        edge_id: "linked:requester",
        kind: "linked_to",
        from: record.node_id,
        to: author.node_id,
        relation: "requester",
      },
    ],
  };
}

/** What the server would do with the draft and its evidence. */
export function createEvidenceGraph(draft: Draft): EvidenceGraph {
  const nodes = new Map<string, GraphNode>();
  const edges = new Map<string, GraphEdge>();
  const add = (edge: GraphEdge) => edges.set(edge.edge_id, edge);
  const request = `request:${draft.case_id}`;
  nodes.set(request, {
    kind: "request",
    node_id: request,
    reference: requestOf(draft.case_id),
  });
  for (const { requirement_id: id, status, evidence_ids, verification } of draft.requirements) {
    const requirement = `requirement:${id}`;
    nodes.set(requirement, {
      kind: "requirement",
      node_id: requirement,
      requirement_id: id,
      status,
    });
    add({ edge_id: `requires:${id}`, kind: "requires", from: request, to: requirement });
    for (const evidence of allEvidence.filter((item) => evidence_ids.includes(item.evidence_id))) {
      const { evidence_id, quote } = evidence;
      const source = sourceNode(evidence);
      nodes.set(evidence_id, { kind: "evidence", node_id: evidence_id, evidence_id, quote });
      nodes.set(source.node_id, source);
      add({
        edge_id: `cites:${id}:${evidence_id}`,
        kind: "cites",
        from: requirement,
        to: evidence_id,
        supported: verification?.supported ?? null,
      });
      add({
        edge_id: `quoted:${evidence_id}`,
        kind: "quoted_from",
        from: evidence_id,
        to: source.node_id,
      });
    }
  }
  for (const { source_id, source_version, supersedes } of allEvidence) {
    if (supersedes === null) continue;
    const [from, to] = [
      sourceNodeId(source_id, source_version),
      sourceNodeId(source_id, supersedes),
    ];
    if (nodes.has(from) && nodes.has(to)) {
      add({ edge_id: `replaces:${from}`, kind: "replaces", from, to });
    }
  }
  recordLinks(nodes).forEach(add);
  return {
    run_id: draft.run_id,
    case_id: draft.case_id,
    draft_revision: draft.draft_revision,
    as_of: AS_OF,
    nodes: [...nodes.values()],
    edges: [...edges.values()],
  };
}

export function createEvidenceGraphHandlers(
  changedDrafts: ReadonlyMap<string, Draft> = new Map(),
  findRun: (runId: string) => { run_id: string; case_id: string } | undefined = () => undefined,
) {
  return [
    http.get("*/v1/runs/:runId/evidence-graph", ({ params }) => {
      const runId = String(params.runId);
      const draft = changedDrafts.get(runId) ?? allDrafts.find((item) => item.run_id === runId);
      if (draft) return HttpResponse.json(createEvidenceGraph(draft));
      const run = findRun(runId);
      return run
        ? HttpResponse.json(createGraphWithoutDraft(run))
        : problem(404, "Not Found", "Run not found.");
    }),
  ];
}
