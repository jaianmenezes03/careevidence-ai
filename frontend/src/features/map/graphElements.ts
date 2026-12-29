import { type Edge, MarkerType, Position } from "@xyflow/react";

import type { GraphNode } from "../../api/proposed/evidenceGraph";
import { columns, columnX, NODE_HEIGHT, NODE_WIDTH, placeNodes } from "./graphLayout";
import type { HeadingNode, RecordNode } from "./MapNode";
import { recordName, recordType } from "./recordNames";
import { type Relation, relationLabels } from "./relations";

const HEADING_HEIGHT = 24;

const nameOf = (node: GraphNode) => `${recordType(node)} ${recordName(node)}`;

export function createNodes(
  nodes: GraphNode[],
  relations: Relation[],
  selectedId: string | undefined,
  actions: Pick<RecordNode["data"], "onSelect" | "onFocus">,
): (RecordNode | HeadingNode)[] {
  const placed = placeNodes(nodes, relations);
  const top = Math.min(...placed.map(({ y }) => y));
  const middle = NODE_HEIGHT / 2;
  return [
    ...columns.flatMap(({ kind, title }, index): HeadingNode[] =>
      placed.some(({ node }) => node.kind === kind)
        ? [
            {
              id: `heading:${kind}`,
              type: "heading",
              position: { x: columnX(index), y: top - HEADING_HEIGHT - 12 },
              width: NODE_WIDTH,
              height: HEADING_HEIGHT,
              data: { title },
            },
          ]
        : [],
    ),
    ...placed.map(({ node, x, y }): RecordNode => ({
      id: node.node_id,
      type: "record",
      position: { x, y },
      width: NODE_WIDTH,
      height: NODE_HEIGHT,
      // React Flow turns the pointer off in boxes that cannot be selected.
      style: { pointerEvents: "all" },
      handles: [
        { id: "in", type: "target", position: Position.Left, x: 0, y: middle },
        { id: "out", type: "source", position: Position.Right, x: NODE_WIDTH, y: middle },
        { id: "side", type: "target", position: Position.Right, x: NODE_WIDTH, y: middle },
      ],
      data: { record: node, selected: node.node_id === selectedId, ...actions },
    })),
  ];
}

export function createEdges(relations: Relation[], selectedId: string | undefined): Edge[] {
  let sideLinks = 0;
  return relations.map(({ edge, from, to }) => {
    const chosen = from.node_id === selectedId || to.node_id === selectedId;
    const refused = edge.kind === "cites" && edge.supported === false;
    const color = refused
      ? "var(--color-danger)"
      : chosen
        ? "var(--color-forest)"
        : "var(--color-control)";
    // Two records of the same column: the line goes around them, and its name is written on it.
    const side = from.kind === to.kind;
    return {
      id: edge.edge_id,
      source: from.node_id,
      target: to.node_id,
      sourceHandle: "out",
      targetHandle: side ? "side" : "in",
      ariaLabel: `${nameOf(from)} ${relationLabels[edge.kind]} ${nameOf(to)}`,
      markerEnd: { type: MarkerType.ArrowClosed, color },
      style: {
        stroke: color,
        strokeWidth: chosen ? 2.5 : 1.25,
        ...(edge.kind === "cites" && edge.supported === null && { strokeDasharray: "5 4" }),
      },
      ...(side && {
        type: "smoothstep",
        pathOptions: { offset: 18 + 16 * sideLinks++ },
        label: edge.kind === "replaces" ? "replaces" : "linked",
        labelStyle: { fill: "var(--color-text)", fontSize: 12 },
        labelBgStyle: { fill: "var(--color-canvas)" },
      }),
    };
  });
}
