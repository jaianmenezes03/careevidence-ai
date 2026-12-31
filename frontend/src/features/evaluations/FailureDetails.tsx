import type { Failure } from "../../api/proposed/evaluationFailures";
import { Badge } from "../../shared/ui/Badge";
import { LongId } from "../../shared/ui/LongId";
import { failureReason, failureStatuses } from "./failureLabels";
import { formatScore } from "./labels";

/** One result, with every reason and the codes to search for in the report. */
export function FailureDetails({ failure }: { failure: Failure }) {
  const { status, direction } = failure;
  return (
    // One block, because the drawer stretches and spaces its direct children.
    <div>
      <p className="mb-2 font-medium">
        <LongId>{failure.case_id}</LongId>
      </p>
      <Badge tone={failureStatuses[status].tone}>{failureStatuses[status].label}</Badge>
      <dl className="my-3 grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-1 [&_dd]:wrap-anywhere [&_dt]:text-secondary">
        <dt>Metric</dt>
        <dd>
          <LongId>{failure.metric_id}</LongId>, {direction} is better
        </dd>
        <dt>Query</dt>
        <dd>{failure.query_id ?? "None, the whole case was scored"}</dd>
        <dt>Run</dt>
        <dd>
          Seed {failure.seed}, repetition {failure.repetition}
        </dd>
        <dt>Score</dt>
        <dd>{scoreText(failure)}</dd>
      </dl>
      <h3 className="mb-1">Why</h3>
      {failure.status !== "success" ? (
        <Reason code={failure.reason_code} />
      ) : failure.findings.length === 0 ? (
        <p>The scorer gave no reason.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {failure.findings.map((finding, index) => (
            // The same item can have the same reason twice.
            <li key={`${String(index)} ${finding.item_id}`}>
              <Reason code={finding.reason_code} />
              <p className="text-secondary">
                Item <LongId>{finding.item_id}</LongId>
              </p>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function scoreText(failure: Failure): string {
  if (failure.status !== "success") return "None. This is not a low score";
  const { value, numerator, denominator } = failure;
  const counts =
    numerator === null || denominator === null
      ? ""
      : `, which is ${formatScore(numerator)} of ${formatScore(denominator)}`;
  return `${formatScore(value)}${counts}`;
}

function Reason({ code }: { code: string }) {
  return (
    <p>
      {failureReason(code)}{" "}
      <code className="text-secondary">
        (<LongId>{code}</LongId>)
      </code>
    </p>
  );
}
