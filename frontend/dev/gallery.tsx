// Development page for checking primitives in a real browser. It is not part of the build.
import "../src/styles/index.css";

import { createRoot } from "react-dom/client";

import { Badge } from "../src/shared/ui/Badge";
import { Button } from "../src/shared/ui/Button";
import { Drawer } from "../src/shared/ui/Drawer";
import { Table, TableCell, TableHeader, TableRow } from "../src/shared/ui/Table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../src/shared/ui/Tabs";

const rows = [
  { id: "case_syn_example_1", tone: "success", status: "Present" },
  { id: "case_syn_example_2", tone: "warning", status: "Missing" },
  { id: "case_syn_example_3", tone: "danger", status: "Contradictory" },
  { id: "case_syn_example_4", tone: "neutral", status: "Unverified" },
  { id: "case_syn_example_5", tone: "info", status: "Running" },
] as const;

function Gallery() {
  return (
    <main className="mx-auto flex max-w-[960px] flex-col gap-6 p-4 compact:p-8">
      <h1>Component gallery</h1>
      <section className="flex flex-wrap gap-3" aria-label="Buttons">
        <Button variant="primary">Open evidence</Button>
        <Button>Request correction</Button>
        <Button variant="ghost">Clear</Button>
        <Button disabled>Mark reviewed</Button>
        <Drawer
          trigger={<Button>Open drawer</Button>}
          title="Case details"
          description="Synthetic example"
        >
          <p>Drawer content.</p>
        </Drawer>
      </section>
      <Tabs defaultValue="cases">
        <TabsList label="Examples">
          <TabsTrigger value="cases">Cases</TabsTrigger>
          <TabsTrigger value="empty">Empty</TabsTrigger>
        </TabsList>
        <TabsContent value="cases">
          <Table label="Example cases" className="min-w-[560px]">
            <thead>
              <TableRow>
                <TableHeader>Case</TableHeader>
                <TableHeader>Status</TableHeader>
                <TableHeader>Updated</TableHeader>
              </TableRow>
            </thead>
            <tbody>
              {rows.map((row) => (
                <TableRow key={row.id}>
                  <TableCell>{row.id}</TableCell>
                  <TableCell>
                    <Badge tone={row.tone}>{row.status}</Badge>
                  </TableCell>
                  <TableCell>Not available</TableCell>
                </TableRow>
              ))}
            </tbody>
          </Table>
        </TabsContent>
        <TabsContent value="empty">
          <h2>Nothing here</h2>
          <p className="text-secondary">Secondary text on the canvas.</p>
        </TabsContent>
      </Tabs>
    </main>
  );
}

const container = document.getElementById("root");
if (container) createRoot(container).render(<Gallery />);
