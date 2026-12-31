import { Table, TableCell, TableHeader, TableRow } from "../../shared/ui/Table";
import { CostBar, CostLegend } from "./CostBar";
import { type ComponentUsage, countCalls, formatCost } from "./costs";
import { basisLabels, componentNames } from "./labels";

/** Two columns, so a phone shows a row whole. */
export function ComponentTable({ components }: { components: ComponentUsage[] }) {
  return (
    <section aria-labelledby="components" className="mb-8">
      <h2 id="components">Cost by component</h2>
      <p className="mb-3 text-secondary">
        Each bar is a share of the known total of its currency, and starts where the one before it
        ended.
      </p>
      <Table label="Costs of each component" className="table-fixed">
        <thead>
          <TableRow>
            <TableHeader className="w-2/5">Component</TableHeader>
            <TableHeader>Cost</TableHeader>
          </TableRow>
        </thead>
        <tbody>
          {components.map((item) => (
            <TableRow key={item.component}>
              <TableCell>
                <p className="font-medium">{componentNames[item.component]}</p>
                <p className="text-secondary">{describeCalls(item)}</p>
              </TableCell>
              <TableCell>
                <Costs item={item} />
              </TableCell>
            </TableRow>
          ))}
        </tbody>
      </Table>
      <CostLegend components={components} />
    </section>
  );
}

function describeCalls({ calls, retries, cached }: ComponentUsage): string {
  return [
    countCalls(calls),
    retries > 0 && `${String(retries)} ${retries === 1 ? "retry" : "retries"}`,
    cached > 0 && `${String(cached)} cached`,
  ]
    .filter(Boolean)
    .join(", ");
}

function Costs({ item: { costs, unknown } }: { item: ComponentUsage }) {
  return (
    <>
      {costs.map(({ currency, nanos, parts }) => (
        <div key={currency}>
          <p>{formatCost(nanos, currency)}</p>
          <p className="text-secondary">
            {parts.length === 1
              ? parts.map((part) => basisLabels[part.basis].label)
              : parts
                  .map(
                    (part) =>
                      `${basisLabels[part.basis].label} ${formatCost(part.nanos, currency)}`,
                  )
                  .join(", ")}
          </p>
          <CostBar parts={parts} />
        </div>
      ))}
      {unknown > 0 && <p>Unknown for {countCalls(unknown)}</p>}
    </>
  );
}
