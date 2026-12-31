import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { useApi } from "../../api/ApiContext";
import type { EvaluationsApi } from "../../api/proposed/evaluations";
import { QueryView } from "../../shared/QueryView";
import { inlineLink } from "../../shared/ui/inlineLink";
import { evaluationSearch } from "./evaluationAddress";
import { evaluationQueries } from "./evaluationQueries";
import { FailureList } from "./FailureList";

interface EvaluationFailuresViewProps {
  api: EvaluationsApi;
  evaluationId: string;
}

export function EvaluationFailuresView({ api, evaluationId }: EvaluationFailuresViewProps) {
  const { workspaceId } = useApi();
  const query = useQuery(evaluationQueries.failures(api, workspaceId, evaluationId));
  return (
    <>
      <p className="mb-4">
        <Link to={{ search: evaluationSearch(evaluationId) }} className={inlineLink}>
          Decision of this candidate
        </Link>
      </p>
      <QueryView query={query} subject="list of failures">
        {(failures) => <FailureList failures={failures} />}
      </QueryView>
    </>
  );
}
