import { useQuery } from "@tanstack/react-query";
import { useId } from "react";
import { useSearchParams } from "react-router";

import { useApi } from "../../api/ApiContext";
import type { EvaluationsApi } from "../../api/proposed/evaluations";
import { QueryView } from "../../shared/QueryView";
import { BASELINE_PARAM } from "./evaluationAddress";
import { evaluationQueries } from "./evaluationQueries";

interface BaselineChoiceProps {
  api: EvaluationsApi;
  evaluationId: string;
  baselineId: string;
}

export function BaselineChoice({ api, evaluationId, baselineId }: BaselineChoiceProps) {
  const { workspaceId } = useApi();
  const id = useId();
  const [, setParams] = useSearchParams();
  const query = useQuery(evaluationQueries.list(api, workspaceId));
  return (
    <QueryView query={query} subject="list of evaluations">
      {({ items }) => {
        const others = items.filter((item) => item.evaluation_id !== evaluationId);
        if (others.length === 0) return <p>There is no other evaluation to compare with.</p>;
        const known = others.some((item) => item.evaluation_id === baselineId);
        return (
          <div className="mb-6 max-w-md">
            <label htmlFor={id} className="mb-1 block text-secondary">
              Baseline
            </label>
            <select
              id={id}
              value={known ? baselineId : ""}
              onChange={(event) => {
                const chosen = event.target.value;
                setParams(
                  (current) => {
                    current.set(BASELINE_PARAM, chosen);
                    return current;
                  },
                  { preventScrollReset: true, replace: true },
                );
              }}
              className="min-h-9 w-full rounded-sm border border-control bg-surface px-3 text-text pointer-coarse:min-h-11"
            >
              {!known && (
                <option value="" disabled>
                  Choose
                </option>
              )}
              {others.map((item) => (
                <option key={item.evaluation_id} value={item.evaluation_id}>
                  {`${item.candidate_id}, dataset ${item.dataset_version}, split ${item.split}`}
                </option>
              ))}
            </select>
          </div>
        );
      }}
    </QueryView>
  );
}
