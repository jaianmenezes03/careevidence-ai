import "@xyflow/react/dist/base.css";

import { ReactFlow, ReactFlowProvider, useReactFlow } from "@xyflow/react";

import type { GraphNode } from "../../api/proposed/evidenceGraph";
import { Button } from "../../shared/ui/Button";
import { createEdges, createNodes } from "./graphElements";
import { isInSight, NODE_HEIGHT, NODE_WIDTH } from "./graphLayout";
import { MapHeading, MapNode } from "./MapNode";
import type { Relation } from "./relations";

const nodeTypes = { record: MapNode, heading: MapHeading };
/** The lines between two sources go around them, on the right. */
const fitOptions = { padding: { x: "16px", y: "16px", right: "110px" } } as const;
const MIN_ZOOM = 0.05;
/** Below this, a box is too small to read or to touch. "Fit all" may go below it, by choice. */
const MIN_FIRST_ZOOM = 0.6;

interface MapGraphProps {
  nodes: GraphNode[];
  relations: Relation[];
  selectedId: string | undefined;
  onSelect: (id: string, opener: HTMLElement) => void;
}

/** The same records and relations as the table, drawn. Loaded only when someone opens it. */
export default function MapGraph(props: MapGraphProps) {
  return (
    <ReactFlowProvider>
      <Canvas {...props} />
    </ReactFlowProvider>
  );
}

function Canvas({ nodes, relations, selectedId, onSelect }: MapGraphProps) {
  const { fitView, getNode, getViewport, getZoom, setCenter, zoomIn, zoomOut } = useReactFlow();

  const showNode = (id: string, button: HTMLElement) => {
    const frame = button.closest(".react-flow");
    const node = getNode(id);
    if (!frame || !node) return;
    const size = { width: frame.clientWidth, height: frame.clientHeight };
    if (isInSight(node.position, getViewport(), size)) return;
    const { x, y } = node.position;
    void setCenter(x + NODE_WIDTH / 2, y + NODE_HEIGHT / 2, { zoom: getZoom() });
  };

  const support = relations.flatMap(({ edge }) => (edge.kind === "cites" ? [edge.supported] : []));
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Button
          onClick={() => {
            void zoomIn();
          }}
        >
          Zoom in
        </Button>
        <Button
          onClick={() => {
            void zoomOut();
          }}
        >
          Zoom out
        </Button>
        <Button
          onClick={() => {
            void fitView(fitOptions);
          }}
        >
          Fit all
        </Button>
      </div>
      <div className="h-[min(70vh,640px)] min-h-[360px] border border-line">
        <ReactFlow
          aria-label="Evidence graph"
          // A new set of records is a new drawing, fitted again.
          key={nodes.map((node) => node.node_id).join(" ")}
          nodes={createNodes(nodes, relations, selectedId, { onSelect, onFocus: showNode })}
          edges={createEdges(relations, selectedId)}
          nodeTypes={nodeTypes}
          forceColorMode="light"
          fitView
          fitViewOptions={{ ...fitOptions, minZoom: MIN_FIRST_ZOOM }}
          minZoom={MIN_ZOOM}
          // Only for reading. The buttons inside the boxes have the focus and the clicks.
          nodesDraggable={false}
          nodesConnectable={false}
          nodesFocusable={false}
          edgesFocusable={false}
          elementsSelectable={false}
          disableKeyboardA11y
          // The wheel moves the page, as everywhere else.
          zoomOnScroll={false}
          preventScrolling={false}
          className="[&_.react-flow\\_\\_attribution_a]:text-secondary!"
        />
      </div>
      <p className="mt-2 text-secondary">
        Lines go from left to right: a request requires, a requirement cites, and a citation is
        quoted from a source.
        {support.includes(null) && " A dashed line is a citation whose support was not checked."}
        {support.includes(false) &&
          " A red line is a citation that does not support its requirement."}
      </p>
    </>
  );
}
