import type { GraphNode } from "../../api/proposed/evidenceGraph";
import { requirementStatuses } from "../../shared/requirementStatuses";
import { Badge } from "../../shared/ui/Badge";
import { LongId } from "../../shared/ui/LongId";
import { recordName, recordType } from "./recordNames";

interface RecordButtonProps {
  node: GraphNode;
  selected?: boolean;
  onSelect: (id: string, opener: HTMLElement) => void;
}

/** A record by its type and name. It opens the details of the record. */
export function RecordButton({ node, selected = false, onSelect }: RecordButtonProps) {
  return (
    <span className="flex flex-col items-start gap-1">
      <button
        type="button"
        aria-pressed={selected}
        onClick={(event) => {
          onSelect(node.node_id, event.currentTarget);
        }}
        className="min-h-6 rounded-sm text-left break-words text-forest underline underline-offset-4 aria-pressed:bg-sage pointer-coarse:min-h-11"
      >
        <span className="text-secondary">{recordType(node)}</span>{" "}
        <LongId>{recordName(node)}</LongId>
      </button>
      {node.kind === "requirement" && (
        <Badge tone={requirementStatuses[node.status].tone}>
          {requirementStatuses[node.status].label}
        </Badge>
      )}
      {node.kind === "source" && !node.in_case && <Badge>Not in this case</Badge>}
    </span>
  );
}
