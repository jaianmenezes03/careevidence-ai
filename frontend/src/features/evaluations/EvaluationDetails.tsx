import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { useApi } from "../../api/ApiContext";
import type { EvaluationsApi } from "../../api/proposed/evaluations";
import { QueryView } from "../../shared/QueryView";
import { inlineLink } from "../../shared/ui/inlineLink";
import { DecisionSummary } from "./DecisionSummary";
import { evaluationQueries } from "./evaluationQueries";
import { GateList } from "./GateList";

interface EvaluationDetailsProps {
  api: EvaluationsApi;
  evaluationId: string;
}

export function EvaluationDetails({ api, evaluationId }: EvaluationDetailsProps) {
  const { workspaceId } = useApi();
  const query = useQuery(evaluationQueries.detail(api, workspaceId, evaluationId));
  return (
    <>
      <p className="mb-4">
        <Link to={{ search: "" }} className={inlineLink}>
          All evaluations
        </Link>
      </p>
      <QueryView query={query} subject="evaluation">
        {(evaluation) => (
          <>
            <DecisionSummary evaluation={evaluation} />
            <GateList decision={evaluation.decision} directions={evaluation.directions} />
          </>
        )}
      </QueryView>
    </>
  );
}
