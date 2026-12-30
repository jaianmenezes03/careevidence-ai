import createClient from "openapi-fetch";
import { z } from "zod";

import { requirementStatusSchema, unwrap } from "./cases";
import { ApiError } from "./errors";
import type { components, paths } from "./generated/schema";

type EvidenceGraphDTO = components["schemas"]["EvidenceGraphDTO"];

// The evidence graph of a run: how its request, requirements, citations and source versions are
// linked. The server decides every link; the browser never adds one.

const nodeSchema = z.discriminatedUnion("kind", [
  z.object({ kind: z.literal("request"), node_id: z.string(), reference: z.string() }),
  z.object({
    kind: z.literal("requirement"),
    node_id: z.string(),
    requirement_id: z.string(),
    status: requirementStatusSchema,
  }),
  z.object({
    kind: z.literal("evidence"),
    node_id: z.string(),
    evidence_id: z.string(),
    quote: z.string(),
  }),
  z.object({
    kind: z.literal("source"),
    node_id: z.string(),
    source_type: z.enum(["document", "fhir", "policy"]),
    reference: z.string(),
    title: z.string().nullable(),
    /** False when a record names this one, but it is not in the case. The rest is then null. */
    in_case: z.boolean(),
    version: z.string().nullable(),
    recorded_at: z.string().nullable(),
    effective_at: z.string().nullable(),
  }),
]);

const edgeBase = { edge_id: z.string(), from: z.string(), to: z.string() };
const edgeSchema = z.discriminatedUnion("kind", [
  z.object({ ...edgeBase, kind: z.literal("requires") }),
  z.object({
    ...edgeBase,
    kind: z.literal("cites"),
    /** As in the draft: null when nobody checked it. */
    supported: z.boolean().nullable(),
  }),
  z.object({ ...edgeBase, kind: z.literal("quoted_from") }),
  z.object({ ...edgeBase, kind: z.literal("replaces") }),
  /** A link stated by a record. The relation is the name used by the case graph of ADR-032. */
  z.object({ ...edgeBase, kind: z.literal("linked_to"), relation: z.string() }),
]);

export type GraphNode = z.infer<typeof nodeSchema>;
export type GraphEdge = z.infer<typeof edgeSchema>;
export type EdgeKind = GraphEdge["kind"];

const ends: Record<EdgeKind, [from: GraphNode["kind"], to: GraphNode["kind"]]> = {
  requires: ["request", "requirement"],
  cites: ["requirement", "evidence"],
  quoted_from: ["evidence", "source"],
  replaces: ["source", "source"],
  linked_to: ["source", "source"],
};

const graphSchema = z
  .object({
    run_id: z.string(),
    case_id: z.string(),
    /** 0 when the run has no draft. The graph then has no requirement and no citation. */
    draft_revision: z.number(),
    as_of: z.string(),
    nodes: z.array(nodeSchema),
    edges: z.array(edgeSchema),
  })
  // A graph with a broken link is refused whole. Hiding the link would hide the problem.
  .refine(({ nodes, edges }) => {
    const kinds = new Map(nodes.map((node) => [node.node_id, node.kind]));
    return (
      kinds.size === nodes.length &&
      new Set(edges.map((edge) => edge.edge_id)).size === edges.length &&
      edges.every(({ kind, from, to }) => {
        const [fromKind, toKind] = ends[kind];
        return kinds.get(from) === fromKind && kinds.get(to) === toKind;
      })
    );
  }, "Repeated IDs, or a link that does not fit its records") satisfies z.ZodType<EvidenceGraphDTO>;

export type EvidenceGraph = z.infer<typeof graphSchema>;

export interface EvidenceGraphApi {
  /** Refuses the graph of another case, so an edited address never mixes two cases. */
  get(caseId: string, runId: string, signal?: AbortSignal): Promise<EvidenceGraph>;
}

export function createEvidenceGraphApi(baseUrl: string): EvidenceGraphApi {
  const client = createClient<paths>({ baseUrl });
  return {
    get: async (caseId, runId, signal) => {
      const graph = await unwrap(
        client.GET("/v1/runs/{run_id}/evidence-graph", {
          params: { path: { run_id: runId } },
          ...(signal ? { signal } : {}),
        }),
        graphSchema,
        signal,
      );
      if (graph.case_id !== caseId || graph.run_id !== runId) throw new ApiError("not-found");
      return graph;
    },
  };
}
