import type { RequirementStatus } from "../../api/proposed/drafts";
import type {
  EdgeKind,
  EvidenceGraph,
  GraphEdge,
  GraphNode,
} from "../../api/proposed/evidenceGraph";

/** Read from the record on the left to the record on the right. */
export const relationLabels: Record<EdgeKind, string> = {
  requires: "requires",
  cites: "cites",
  quoted_from: "is quoted from",
  replaces: "replaces",
  linked_to: "is linked to",
};

export interface Relation {
  edge: GraphEdge;
  from: GraphNode;
  to: GraphNode;
}

export interface RelationFilter {
  kind?: EdgeKind | undefined;
  /** Shows the requirements with this status, and all that their citations lead to. */
  status?: RequirementStatus | undefined;
}

/** The links with their records, in the order of the server. */
export function listRelations({ nodes, edges }: EvidenceGraph): Relation[] {
  const byId = new Map(nodes.map((node) => [node.node_id, node]));
  return edges.flatMap((edge) => {
    const [from, to] = [byId.get(edge.from), byId.get(edge.to)];
    return from && to ? [{ edge, from, to }] : [];
  });
}

/** Records that follow from the requirements with one status. */
function reachedFrom(relations: Relation[], status: RequirementStatus): Set<string> {
  const reached = new Set<string>();
  const pending = relations
    .flatMap(({ from, to }) => [from, to])
    .filter((node) => node.kind === "requirement" && node.status === status)
    .map((node) => node.node_id);
  for (let id = pending.pop(); id !== undefined; id = pending.pop()) {
    if (reached.has(id)) continue;
    reached.add(id);
    for (const { edge } of relations) if (edge.from === id) pending.push(edge.to);
  }
  return reached;
}

export function filterRelations(relations: Relation[], { kind, status }: RelationFilter) {
  const reached = status && reachedFrom(relations, status);
  return relations.filter(
    ({ edge }) =>
      (!kind || edge.kind === kind) &&
      (!reached || reached.has(edge.kind === "requires" ? edge.to : edge.from)),
  );
}

/** The requirement that cites it, to open the citation in the review. */
export const citedBy = (relations: Relation[], node: GraphNode) =>
  relations
    .filter(({ edge }) => edge.kind === "cites" && edge.to === node.node_id)
    .flatMap(({ from }) => (from.kind === "requirement" ? [from.requirement_id] : []));
