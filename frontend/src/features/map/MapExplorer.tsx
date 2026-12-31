import { lazy, Suspense, useRef } from "react";
import { useSearchParams } from "react-router";

import type { EvidenceGraph } from "../../api/proposed/evidenceGraph";
import { Drawer } from "../../shared/ui/Drawer";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../shared/ui/Tabs";
import { useMediaQuery } from "../../shared/useMediaQuery";
import { readFilter, readView, RECORD_PARAM, VIEW_PARAM, withValue } from "./mapAddress";
import { RecordButton } from "./RecordButton";
import { RecordDetails } from "./RecordDetails";
import { RelationFilters } from "./RelationFilters";
import { filterRelations, listRelations } from "./relations";
import { RelationTable } from "./RelationTable";

const MapGraph = lazy(() => import("./MapGraph"));

/** The links of a graph, and one chosen record beside them. In a drawer on a narrow screen. */
export function MapExplorer({ graph }: { graph: EvidenceGraph }) {
  const [params, setParams] = useSearchParams();
  const lastOpener = useRef<HTMLElement>(null);
  // Same width as the "desktop" breakpoint in tokens.css.
  const sideBySide = useMediaQuery("(min-width: 1280px)");
  // Same width as the "compact" breakpoint. A phone starts with the table, which it can show whole.
  const wide = useMediaQuery("(min-width: 900px)");
  const view = readView(params) ?? (wide ? "graph" : "table");
  const relations = listRelations(graph);
  const filter = readFilter(params);
  const visible = filterRelations(relations, filter);
  const inSight = new Set(visible.flatMap(({ from, to }) => [from, to]));
  // Without a filter, a record that has no relation is also drawn.
  const drawn =
    filter.kind || filter.status ? graph.nodes.filter((node) => inSight.has(node)) : graph.nodes;
  const selected = graph.nodes.find((node) => node.node_id === params.get(RECORD_PARAM));

  const linked = new Set(graph.edges.flatMap(({ from, to }) => [from, to]));
  const alone = graph.nodes.filter((node) => !linked.has(node.node_id));

  const select = (id: string) => {
    setParams((current) => withValue(current, RECORD_PARAM, id), { preventScrollReset: true });
  };
  const open = (id: string, opener: HTMLElement) => {
    lastOpener.current = opener;
    select(id);
  };
  const details = selected && (
    <RecordDetails
      node={selected}
      graph={graph}
      relations={relations}
      onSelect={(id) => {
        // The button that was used goes away, so the focus goes to the title of the panel.
        document.getElementById("record")?.focus();
        select(id);
      }}
    />
  );

  return (
    <div className="grid gap-8 desktop:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <section aria-labelledby="relations" className="min-w-0">
        <h2 id="relations">Relations</h2>
        <RelationFilters />
        <p role="status" className="mb-2 text-secondary">
          {visible.length} of {relations.length} relations, between {graph.nodes.length} records
        </p>
        <Tabs
          value={view}
          onValueChange={(value) => {
            setParams((current) => withValue(current, VIEW_PARAM, value), {
              preventScrollReset: true,
              replace: true,
            });
          }}
        >
          <TabsList label="View of the relations">
            <TabsTrigger value="graph">Graph</TabsTrigger>
            <TabsTrigger value="table">Table</TabsTrigger>
          </TabsList>
          <TabsContent value="graph">
            {drawn.length > 0 && (
              <Suspense fallback={<p>Opening the graph…</p>}>
                <MapGraph
                  nodes={drawn}
                  relations={visible}
                  selectedId={selected?.node_id}
                  onSelect={open}
                />
              </Suspense>
            )}
          </TabsContent>
          <TabsContent value="table">
            {visible.length > 0 && (
              <RelationTable relations={visible} selectedId={selected?.node_id} onSelect={open} />
            )}
          </TabsContent>
        </Tabs>
        {view === "table" && alone.length > 0 && (
          <>
            <h3 id="alone" className="mt-6 mb-2">
              Records without a relation
            </h3>
            <ul aria-labelledby="alone" className="flex flex-col gap-3">
              {alone.map((node) => (
                <li key={node.node_id}>
                  <RecordButton node={node} selected={node === selected} onSelect={open} />
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
      {sideBySide ? (
        <section aria-labelledby="record" className="min-w-0 border-l border-line pl-8">
          <div className="sticky top-6">
            <h2 id="record" tabIndex={-1} className="mb-3">
              Record
            </h2>
            {details ?? <p className="text-secondary">Choose a record to see its details.</p>}
          </div>
        </section>
      ) : (
        <Drawer
          open={Boolean(details)}
          onOpenChange={() => {
            select("");
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            // Opened from a link, there is no button to go back to.
            (lastOpener.current ?? document.getElementById("main"))?.focus();
          }}
          title="Record"
          description="What the graph says about it."
        >
          {details}
        </Drawer>
      )}
    </div>
  );
}
