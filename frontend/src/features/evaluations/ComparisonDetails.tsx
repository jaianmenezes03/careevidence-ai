import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { useApi } from "../../api/ApiContext";
import type { EvaluationsApi } from "../../api/proposed/evaluations";
import { QueryView } from "../../shared/QueryView";
import { inlineLink } from "../../shared/ui/inlineLink";
import { BaselineChoice } from "./BaselineChoice";
import { ComparisonSummary } from "./ComparisonSummary";
import { evaluationSearch } from "./evaluationAddress";
import { evaluationQueries } from "./evaluationQueries";
import { MetricComparisonTable } from "./MetricComparisonTable";

interface ComparisonDetailsProps {
  api: EvaluationsApi;
  evaluationId: string;
  /** Empty while nobody chose one. */
  baselineId: string;
}

export function ComparisonDetails(props: ComparisonDetailsProps) {
  const { evaluationId, baselineId } = props;
  return (
    <>
      <p className="mb-4">
        <Link to={{ search: evaluationSearch(evaluationId) }} className={inlineLink}>
          Decision of this candidate
        </Link>
      </p>
      <BaselineChoice {...props} />
      {baselineId === "" ? (
        <p>Choose the baseline to compare this candidate with.</p>
      ) : baselineId === evaluationId ? (
        <p>A candidate cannot be compared with itself. Choose another baseline.</p>
      ) : (
        <LoadedComparison key={`${evaluationId} ${baselineId}`} {...props} />
      )}
    </>
  );
}

function LoadedComparison({ api, evaluationId, baselineId }: ComparisonDetailsProps) {
  const { workspaceId } = useApi();
  const query = useQuery(evaluationQueries.comparison(api, workspaceId, evaluationId, baselineId));
  return (
    <QueryView query={query} subject="comparison">
      {(comparison) => (
        <>
          <ComparisonSummary comparison={comparison} />
          <MetricComparisonTable comparison={comparison} />
        </>
      )}
    </QueryView>
  );
}
