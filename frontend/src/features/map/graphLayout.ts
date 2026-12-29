import type { GraphNode } from "../../api/proposed/evidenceGraph";
import type { Relation } from "./relations";

export const NODE_WIDTH = 190;
export const NODE_HEIGHT = 76;
const COLUMN_STEP = NODE_WIDTH + 70;
const ROW_STEP = NODE_HEIGHT + 14;

export const columns: { kind: GraphNode["kind"]; title: string }[] = [
  { kind: "request", title: "Request" },
  { kind: "requirement", title: "Requirements" },
  { kind: "evidence", title: "Citations" },
  { kind: "source", title: "Sources" },
];

export interface PlacedNode {
  node: GraphNode;
  x: number;
  y: number;
}

export const columnX = (index: number) => index * COLUMN_STEP;

/**
 * One column for each kind of record, so the same graph always has the same drawing. Inside a
 * column, a record comes in the order of the first one that leads to it, then of the server.
 */
export function placeNodes(nodes: GraphNode[], relations: Relation[]): PlacedNode[] {
  const rows = new Map<string, number>();
  const ordered = columns.map(({ kind }) => {
    const firstLink = new Map<string, number>();
    for (const { from, to } of relations) {
      const row = rows.get(from.node_id);
      if (to.kind !== kind || from.kind === kind || row === undefined) continue;
      firstLink.set(to.node_id, Math.min(row, firstLink.get(to.node_id) ?? Infinity));
    }
    // Not a subtraction: two records without a link would give NaN.
    const place = (node: GraphNode) => firstLink.get(node.node_id) ?? Number.MAX_SAFE_INTEGER;
    const column = nodes
      .filter((node) => node.kind === kind)
      .sort((first, second) => place(first) - place(second));
    column.forEach((node, row) => rows.set(node.node_id, row));
    return column;
  });
  const longest = Math.max(...ordered.map((column) => column.length));
  return ordered.flatMap((column, index) =>
    column.map((node, row) => ({
      node,
      x: columnX(index),
      y: (row + (longest - column.length) / 2) * ROW_STEP,
    })),
  );
}
