import type { GraphEdge } from "../../api/proposed/evidenceGraph";
import { Badge } from "../../shared/ui/Badge";
import { relationLabels } from "./relations";

function Support({ supported }: { supported: boolean | null }) {
  if (supported === null) return <Badge>Support not checked</Badge>;
  return supported ? (
    <Badge tone="success">Supported</Badge>
  ) : (
    <Badge tone="danger">Not supported</Badge>
  );
}

export function RelationText({ edge }: { edge: GraphEdge }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
      {relationLabels[edge.kind]}
      {edge.kind === "cites" && <Support supported={edge.supported} />}
      {edge.kind === "linked_to" && (
        <span className="break-all text-secondary">({edge.relation})</span>
      )}
    </span>
  );
}
