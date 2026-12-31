import { useQuery } from "@tanstack/react-query";

import { useApi } from "../../api/ApiContext";
import type { RetrievalApi } from "../../api/proposed/retrieval";
import { QueryView } from "../../shared/QueryView";
import type { Choice } from "./choice";
import { ResultComparison } from "./ResultComparison";
import { retrievalQueries } from "./retrievalQueries";

/** Reads the two results. One list alone is not shown, because it compares nothing. */
export function VariantComparison({ api, choice }: { api: RetrievalApi; choice: Choice }) {
  const { workspaceId } = useApi();
  const { caseId, queryId } = choice;
  const read = (variant: string) =>
    retrievalQueries.result(api, workspaceId, { caseId, queryId, variant });
  const baselineQuery = useQuery(read(choice.baseline));
  const challengerQuery = useQuery(read(choice.challenger));
  return (
    <QueryView query={baselineQuery} subject={`result of ${choice.baseline}`}>
      {(baseline) => (
        <QueryView query={challengerQuery} subject={`result of ${choice.challenger}`}>
          {(challenger) => <ResultComparison baseline={baseline} challenger={challenger} />}
        </QueryView>
      )}
    </QueryView>
  );
}
