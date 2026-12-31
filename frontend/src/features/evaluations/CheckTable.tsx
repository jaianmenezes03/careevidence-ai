import { Link, useSearchParams } from "react-router";

import type { Evaluation, GateCheck } from "../../api/proposed/evaluations";
import { Badge } from "../../shared/ui/Badge";
import { inlineLink } from "../../shared/ui/inlineLink";
import { LongId } from "../../shared/ui/LongId";
import { Table, TableCell, TableHeader, TableRow } from "../../shared/ui/Table";
import { EVALUATION_PARAM } from "./evaluationAddress";
import { failuresSearch } from "./failureAddress";
import { formatScore, gateStatuses, reasonTexts, ruleText } from "./labels";

interface CheckTableProps {
  gateId: string;
  checks: GateCheck[];
  directions: Evaluation["directions"];
}

export function CheckTable({ gateId, checks, directions }: CheckTableProps) {
  return (
    <Table label={`Checks of ${gateId}`} className="mt-2 table-fixed">
      <thead>
        <TableRow>
          <TableHeader>Check</TableHeader>
          <TableHeader>Result</TableHeader>
        </TableRow>
      </thead>
      <tbody>
        {checks.map((check) => (
          // One metric can be checked more than once, for other queries or another rule.
          <TableRow key={JSON.stringify([check.metric_id, check.rule, check.queries])}>
            <TableCell>
              <p className="font-medium">
                <LongId>{check.metric_id}</LongId>
              </p>
              <p className="text-secondary">{ruleText(check, directions[check.metric_id])}</p>
              <QueryChoice check={check} />
            </TableCell>
            <TableCell>
              <CheckResult check={check} />
            </TableCell>
          </TableRow>
        ))}
      </tbody>
    </Table>
  );
}

function QueryChoice({ check: { queries } }: { check: GateCheck }) {
  if (!queries) return null;
  const chosen = [
    queries.wording && `wording ${queries.wording}`,
    queries.channel && `channel ${queries.channel}`,
  ].filter(Boolean);
  return <p className="text-secondary">Only queries with {chosen.join(" and ")}</p>;
}

function CheckResult({ check }: { check: GateCheck }) {
  const { status, value, reason, imperfect, status_counts: counts } = check;
  // Zeros are left out, except for the two counts that say how much the value is worth.
  const others = [
    [check.missing, "missing"],
    [counts.error, "with an error"],
    [counts.skipped, "skipped"],
    [counts.not_applicable, "not applicable"],
    [check.other_scorers, "from another scorer, not counted"],
  ] as const;
  return (
    <>
      <Badge tone={gateStatuses[status].tone}>{gateStatuses[status].label}</Badge>
      <p className="mt-1">{value === null ? "No value" : `Mean ${formatScore(value)}`}</p>
      <p className="text-secondary">
        {[
          `${String(counts.success)} scored of ${String(check.planned)} planned`,
          ...others
            .filter(([count]) => count > 0)
            .map(([count, label]) => `${String(count)} ${label}`),
        ].join(", ")}
      </p>
      {reason && <p>{reasonTexts[reason]}</p>}
      {imperfect.length > 0 && (
        <>
          <p>
            Below the best score: <LongId>{imperfect.join(", ")}</LongId>
          </p>
          <FailuresLink metricId={check.metric_id} />
        </>
      )}
    </>
  );
}

function FailuresLink({ metricId }: { metricId: string }) {
  const [params] = useSearchParams();
  const search = failuresSearch(params.get(EVALUATION_PARAM) ?? "", metricId);
  return (
    // The name starts with the text in sight, so a voice command finds it (WCAG 2.5.3).
    <Link to={{ search }} aria-label={`See why, failures of ${metricId}`} className={inlineLink}>
      See why
    </Link>
  );
}
