import { Handle, type Node, type NodeProps, Position } from "@xyflow/react";

import type { GraphNode } from "../../api/proposed/evidenceGraph";
import { requirementStatuses } from "../../shared/requirementStatuses";
import { Badge } from "../../shared/ui/Badge";
import { recordName, recordType } from "./recordNames";

export type RecordNode = Node<
  {
    record: GraphNode;
    selected: boolean;
    onSelect: (id: string, opener: HTMLElement) => void;
    /** With the keyboard, a record out of sight has to come into view. */
    onFocus: (id: string, button: HTMLElement) => void;
  },
  "record"
>;

/** Where the lines touch the box. They are only drawn, never used to connect. */
const ends = [
  { id: "in", type: "target", position: Position.Left },
  { id: "out", type: "source", position: Position.Right },
  { id: "side", type: "target", position: Position.Right },
] as const;

/** One record as a box. The whole box is the button that opens its details. */
export function MapNode({ data: { record, selected, onSelect, onFocus } }: NodeProps<RecordNode>) {
  return (
    <>
      <button
        type="button"
        aria-pressed={selected}
        onClick={(event) => {
          onSelect(record.node_id, event.currentTarget);
        }}
        onFocus={(event) => {
          // Not for a tap: the box would move away before the finger is up, and the tap be lost.
          if (event.currentTarget.matches(":focus-visible")) {
            onFocus(record.node_id, event.currentTarget);
          }
        }}
        className="grid size-full grid-cols-[minmax(0,1fr)_auto] content-start gap-x-2 gap-y-1 rounded-sm border border-control bg-surface px-2.5 py-2 text-left hover:bg-surface-subtle aria-pressed:border-forest aria-pressed:bg-sage"
      >
        {/* The badge takes the place of the type, which the column already says. */}
        <span
          className={
            record.kind === "requirement"
              ? "sr-only"
              : "text-[12px] whitespace-nowrap text-secondary"
          }
        >
          {recordType(record)}
        </span>{" "}
        <span className="col-span-2 row-start-2 line-clamp-2 text-[13px] leading-[18px] break-words text-ink">
          {recordName(record)}
        </span>{" "}
        {record.kind === "requirement" && (
          <span className="col-start-1 row-start-1">
            <Badge tone={requirementStatuses[record.status].tone}>
              {requirementStatuses[record.status].label}
            </Badge>
          </span>
        )}
        {record.kind === "source" && !record.in_case && (
          <span className="col-start-2 row-start-1">
            <Badge>Not in case</Badge>
          </span>
        )}
      </button>
      {ends.map((end) => (
        <Handle key={end.id} {...end} isConnectable={false} className="opacity-0" />
      ))}
    </>
  );
}

export type HeadingNode = Node<{ title: string }, "heading">;

export function MapHeading({ data }: NodeProps<HeadingNode>) {
  return <p className="font-medium text-secondary">{data.title}</p>;
}
