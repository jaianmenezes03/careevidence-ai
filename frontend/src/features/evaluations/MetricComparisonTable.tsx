import type { EvaluationComparison } from "../../api/proposed/evaluationComparison";
import { LongId } from "../../shared/ui/LongId";
import { Table, TableCell, TableHeader, TableRow } from "../../shared/ui/Table";
import { findLimit } from "./intervalScale";
import { countsText, formatGain } from "./labels";
import { MetricOutcome } from "./MetricOutcome";

/** Two columns, so a phone shows a row whole. The order is the one of the server. */
export function MetricComparisonTable({ comparison }: { comparison: EvaluationComparison }) {
  const { metrics } = comparison;
  const limit = findLimit(metrics.map(({ outcome }) => outcome));
  return (
    <section aria-labelledby="metrics">
      <h2 id="metrics">Metrics</h2>
      {metrics.length === 0 ? (
        <p className="mt-2">No metric was compared.</p>
      ) : (
        <>
          <p className="my-2 text-secondary">
            A positive gain is always better for the challenger, also when lower is better.
            {limit > 0 &&
              ` Every drawing goes from ${formatGain(-limit)} to ${formatGain(limit)}, with zero at the dashed line.`}
          </p>
          <Table label="Comparison by metric" className="table-fixed">
            <thead>
              <TableRow>
                <TableHeader>Metric</TableHeader>
                <TableHeader>Gain of the challenger</TableHeader>
              </TableRow>
            </thead>
            <tbody>
              {metrics.map((metric) => (
                <TableRow key={metric.metric_id}>
                  <TableCell>
                    <p className="font-medium">
                      <LongId>{metric.metric_id}</LongId>
                    </p>
                    <p className="text-secondary">
                      {metric.direction === "lower" ? "Lower" : "Higher"} is better
                    </p>
                    <p className="mt-1">Baseline: {countsText(metric.baseline_counts)}</p>
                    <p>Challenger: {countsText(metric.challenger_counts)}</p>
                  </TableCell>
                  <TableCell>
                    <MetricOutcome outcome={metric.outcome} limit={limit} />
                  </TableCell>
                </TableRow>
              ))}
            </tbody>
          </Table>
        </>
      )}
    </section>
  );
}
