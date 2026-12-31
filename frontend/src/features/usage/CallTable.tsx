import type { UsageEvent } from "../../api/proposed/usage";
import { Badge } from "../../shared/ui/Badge";
import { LongId } from "../../shared/ui/LongId";
import { Table, TableCell, TableHeader, TableRow } from "../../shared/ui/Table";
import { Timestamp } from "../../shared/ui/Timestamp";
import { formatCost } from "./costs";
import { basisLabels, componentNames } from "./labels";

/** Every call once, in the order of the server. A retry has its own row. */
export function CallTable({ calls }: { calls: UsageEvent[] }) {
  return (
    <section aria-labelledby="calls">
      <h2 id="calls" className="mb-3">
        Calls
      </h2>
      <Table label="Every call" className="table-fixed">
        <thead>
          <TableRow>
            <TableHeader>Call</TableHeader>
            <TableHeader>Cost and tokens</TableHeader>
          </TableRow>
        </thead>
        <tbody>
          {calls.map((call) => (
            <TableRow key={call.call_id}>
              <TableCell>
                <p className="font-medium">{componentNames[call.component]}</p>
                <p>
                  <LongId>{call.call_id}</LongId>
                </p>
                {call.retry_of !== null && (
                  <p>
                    Retry of <LongId>{call.retry_of}</LongId>
                  </p>
                )}
                <p className="text-secondary">
                  <LongId>{call.route}</LongId>
                </p>
                <p className="text-secondary">
                  <Timestamp value={call.occurred_at} precise />
                </p>
              </TableCell>
              <TableCell>
                <CallCost call={call} />
                <p className="text-secondary">{describeTokens(call)}</p>
              </TableCell>
            </TableRow>
          ))}
        </tbody>
      </Table>
    </section>
  );
}

function CallCost({ call: { cost, cached } }: { call: UsageEvent }) {
  return (
    <>
      {cost.basis === "unknown" ? (
        <>
          <Badge tone="warning">Unknown cost</Badge>
          <p className="text-secondary">
            <LongId>{cost.reason_code}</LongId>
          </p>
        </>
      ) : (
        <>
          <p>{formatCost(cost.amount_nanos, cost.currency)}</p>
          <p className="text-secondary">{basisLabels[cost.basis].label}</p>
        </>
      )}
      {cached && <Badge tone="info">Cached</Badge>}
    </>
  );
}

const count = new Intl.NumberFormat("en-US");

function describeTokens({ input_tokens: input, output_tokens: output }: UsageEvent): string {
  if (input === null && output === null) return "Tokens not recorded";
  return [
    input === null ? "input not recorded" : `${count.format(input)} in`,
    output === null ? "output not recorded" : `${count.format(output)} out`,
  ].join(", ");
}
