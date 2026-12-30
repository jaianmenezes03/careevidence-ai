import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { useApi } from "../../api/ApiContext";
import type { EvaluationsApi } from "../../api/proposed/evaluations";
import { QueryView } from "../../shared/QueryView";
import { inlineLink } from "../../shared/ui/inlineLink";
import { DecisionSummary } from "./DecisionSummary";
import { evaluationSearch } from "./evaluationAddress";
import { evaluationQueries } from "./evaluationQueries";
import { failuresSearch } from "./failureAddress";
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
            <p className="mb-8 flex flex-wrap gap-x-6 gap-y-2">
              <Link to={{ search: failuresSearch(evaluationId) }} className={inlineLink}>
                Failures by case
              </Link>
              <Link to={{ search: evaluationSearch(evaluationId, "") }} className={inlineLink}>
                Compare with another candidate
              </Link>
            </p>
            <GateList decision={evaluation.decision} directions={evaluation.directions} />
          </>
        )}
      </QueryView>
    </>
  );
}
