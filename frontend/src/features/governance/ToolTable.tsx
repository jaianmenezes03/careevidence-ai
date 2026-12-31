import type { ToolPermission } from "../../api/proposed/permissions";
import { Badge } from "../../shared/ui/Badge";
import { LongId } from "../../shared/ui/LongId";
import { Table, TableCell, TableHeader, TableRow } from "../../shared/ui/Table";
import { describeCode } from "./labels";

/** Two columns, so a phone shows a row whole. */
export function ToolTable({ tools }: { tools: ToolPermission[] }) {
  return (
    <section aria-labelledby="tools" className="mb-8">
      <h2 id="tools">Tools of the run</h2>
      <p className="mb-3 text-secondary">
        Every tool only reads. A tool that is not in this list is denied.
      </p>
      {tools.length === 0 ? (
        <p>The server listed no tool, so the run may use none.</p>
      ) : (
        <Table label="Tools and their permission" className="table-fixed">
          <thead>
            <TableRow>
              <TableHeader className="w-3/5">Tool</TableHeader>
              <TableHeader>Permission and limits</TableHeader>
            </TableRow>
          </thead>
          <tbody>
            {tools.map((tool) => (
              <TableRow key={tool.name}>
                <TableCell>
                  <p className="font-medium">
                    <LongId>{tool.name}</LongId>
                  </p>
                  <p>{tool.description}</p>
                  <p className="wrap-anywhere text-secondary">
                    Version {tool.version}, definition {tool.definition_sha256.slice(0, 12)}
                  </p>
                </TableCell>
                <TableCell>
                  <Permission tool={tool} />
                </TableCell>
              </TableRow>
            ))}
          </tbody>
        </Table>
      )}
    </section>
  );
}

const number = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });

function Permission({ tool: { state, denied_reason: reason, limits } }: { tool: ToolPermission }) {
  if (state === "denied") {
    return (
      <>
        <Badge tone="danger">Denied</Badge>
        <p className="wrap-anywhere">
          {reason === null ? "The server gave no reason" : describeCode(reason)}
        </p>
      </>
    );
  }
  return (
    <>
      <Badge tone="success">Allowed, read only</Badge>
      <p className="text-secondary">
        Each call: up to {number.format(limits.records)} records,{" "}
        {number.format(limits.bytes / 1024)} KiB and {number.format(limits.seconds)} seconds
      </p>
    </>
  );
}
