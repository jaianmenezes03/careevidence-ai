import type { Failure } from "../../api/proposed/evaluationFailures";
import { Badge } from "../../shared/ui/Badge";
import { inlineLink } from "../../shared/ui/inlineLink";
import { LongId } from "../../shared/ui/LongId";
import { Table, TableCell, TableHeader, TableRow } from "../../shared/ui/Table";
import { failureReason, failureStatuses } from "./failureLabels";
import { formatScore } from "./labels";

interface FailureTableProps {
  items: Failure[];
  selectedId: string | null;
  onSelect: (resultId: string, button: HTMLElement) => void;
}

/** Two columns, so a phone shows a row whole. The order is the one of the server. */
export function FailureTable({ items, selectedId, onSelect }: FailureTableProps) {
  return (
    <Table label="Failures" className="table-fixed">
      <thead>
        <TableRow>
          <TableHeader>Case and metric</TableHeader>
          <TableHeader>What happened</TableHeader>
        </TableRow>
      </thead>
      <tbody>
        {items.map((item) => (
          <TableRow key={item.result_id} aria-selected={item.result_id === selectedId}>
            <TableCell>
              <button
                type="button"
                aria-label={`${item.case_id}, ${item.query_id === null ? "" : `query ${item.query_id}, `}${item.metric_id}`}
                aria-pressed={item.result_id === selectedId}
                onClick={(event) => {
                  onSelect(item.result_id, event.currentTarget);
                }}
                className={`${inlineLink} cursor-pointer text-left`}
              >
                <LongId>{item.case_id}</LongId>
              </button>
              {item.query_id !== null && (
                <p className="text-secondary">
                  Query <LongId>{item.query_id}</LongId>
                </p>
              )}
              <p className="text-secondary">
                <LongId>{item.metric_id}</LongId>
              </p>
            </TableCell>
            <TableCell>
              <Badge tone={failureStatuses[item.status].tone}>
                {failureStatuses[item.status].label}
              </Badge>
              <FailureCause failure={item} />
            </TableCell>
          </TableRow>
        ))}
      </tbody>
    </Table>
  );
}

function FailureCause({ failure }: { failure: Failure }) {
  if (failure.status !== "success") {
    return <p className="mt-1">{failureReason(failure.reason_code)}</p>;
  }
  const reasons = new Set(failure.findings.map((finding) => failureReason(finding.reason_code)));
  return (
    <>
      <p className="mt-1">Score {formatScore(failure.value)}</p>
      <p>{[...reasons].join(". ") || "The scorer gave no reason"}</p>
    </>
  );
}
