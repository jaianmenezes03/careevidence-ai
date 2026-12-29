import { Badge } from "../../shared/ui/Badge";
import { Table, TableCell, TableHeader, TableRow } from "../../shared/ui/Table";
import { Timestamp } from "../../shared/ui/Timestamp";
import { attemptOutcomes } from "./taskStatuses";
import { formatDuration, type Span } from "./timeline";

/** Every attempt as text, by its start. */
export function AttemptTable({ spans }: { spans: Span[] }) {
  return (
    <details className="mt-3">
      <summary className="inline-flex min-h-9 cursor-pointer items-center text-forest underline underline-offset-4 pointer-coarse:min-h-11">
        Times of each attempt
      </summary>
      <Table label="Times of each attempt">
        <thead>
          <TableRow>
            <TableHeader>Task</TableHeader>
            <TableHeader>Attempt</TableHeader>
            <TableHeader>Result</TableHeader>
            <TableHeader>Duration</TableHeader>
            <TableHeader>Started</TableHeader>
            <TableHeader>Ended</TableHeader>
          </TableRow>
        </thead>
        <tbody>
          {spans.map(({ task, attempt, start, end, kind }) => (
            <TableRow key={`${task.task_id}/${String(attempt.attempt)}`}>
              <TableHeader scope="row" className="py-3 align-top text-[14px] text-text">
                {task.role}
              </TableHeader>
              <TableCell>{attempt.attempt}</TableCell>
              <TableCell>
                <Result span={{ attempt, kind }} />
              </TableCell>
              <TableCell className="whitespace-nowrap">
                {end === null
                  ? "Unknown"
                  : `${formatDuration(end - start)}${kind === "open" ? " so far" : ""}`}
              </TableCell>
              <TableCell className="whitespace-nowrap">
                <Timestamp value={attempt.started_at} precise />
              </TableCell>
              <TableCell className="whitespace-nowrap">
                {attempt.ended_at ? (
                  <Timestamp value={attempt.ended_at} precise />
                ) : kind === "open" ? (
                  "Not yet"
                ) : (
                  "Not recorded"
                )}
              </TableCell>
            </TableRow>
          ))}
        </tbody>
      </Table>
    </details>
  );
}

function Result({ span: { attempt, kind } }: { span: Pick<Span, "attempt" | "kind"> }) {
  if (attempt.outcome === null) {
    return kind === "open" ? <Badge tone="info">Running</Badge> : <Badge>Not recorded</Badge>;
  }
  const { label, tone } = attemptOutcomes[attempt.outcome];
  return (
    <>
      <Badge tone={tone}>{label}</Badge>
      {attempt.reason_code !== null && (
        <span className="text-secondary"> ({attempt.reason_code})</span>
      )}
    </>
  );
}
