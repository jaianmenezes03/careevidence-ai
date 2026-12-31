import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { useApi } from "../../api/ApiContext";
import type { EvaluationsApi, EvaluationSummary } from "../../api/proposed/evaluations";
import { QueryView } from "../../shared/QueryView";
import { inlineLink } from "../../shared/ui/inlineLink";
import { Table, TableCell, TableHeader, TableRow } from "../../shared/ui/Table";
import { Timestamp } from "../../shared/ui/Timestamp";
import { EVALUATION_PARAM } from "./evaluationAddress";
import { evaluationQueries } from "./evaluationQueries";
import { DecisionBadges } from "./DecisionBadges";

export function EvaluationList({ api }: { api: EvaluationsApi }) {
  const { workspaceId } = useApi();
  const query = useQuery(evaluationQueries.list(api, workspaceId));
  return (
    <QueryView query={query} subject="list of evaluations">
      {({ items }) =>
        items.length === 0 ? (
          <p>No candidate was evaluated in this workspace yet.</p>
        ) : (
          <EvaluationTable items={items} />
        )
      }
    </QueryView>
  );
}

/** Two columns, so a phone shows a row whole. */
function EvaluationTable({ items }: { items: EvaluationSummary[] }) {
  return (
    <Table label="Evaluations" className="table-fixed">
      <thead>
        <TableRow>
          <TableHeader>Candidate</TableHeader>
          <TableHeader>Decision</TableHeader>
        </TableRow>
      </thead>
      <tbody>
        {items.map((item) => (
          <TableRow key={item.evaluation_id}>
            <TableCell>
              <Link
                to={{
                  search: new URLSearchParams({
                    [EVALUATION_PARAM]: item.evaluation_id,
                  }).toString(),
                }}
                className={inlineLink}
              >
                {item.candidate_id}
              </Link>
              <p className="text-secondary">
                <Timestamp value={item.evaluated_at} />
              </p>
            </TableCell>
            <TableCell>
              <DecisionBadges status={item.status} origin={item.origin} />
              <p className="mt-1 break-words text-secondary">
                Dataset {item.dataset_version}, split {item.split}
              </p>
            </TableCell>
          </TableRow>
        ))}
      </tbody>
    </Table>
  );
}
