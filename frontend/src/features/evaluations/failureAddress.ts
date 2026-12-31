import type { Failure, FailureStatus } from "../../api/proposed/evaluationFailures";
import { EVALUATION_PARAM } from "./evaluationAddress";
import { failureStatuses } from "./failureLabels";

// The filters and the chosen failure live in the address, so a link shows the same thing.
export const VIEW_PARAM = "view";
export const FAILURES_VIEW = "failures";
export const METRIC_PARAM = "metric";
export const STATUS_PARAM = "status";
export const RESULT_PARAM = "result";

export const failuresSearch = (evaluationId: string, metricId?: string): string =>
  new URLSearchParams({
    [EVALUATION_PARAM]: evaluationId,
    [VIEW_PARAM]: FAILURES_VIEW,
    ...(metricId !== undefined && { [METRIC_PARAM]: metricId }),
  }).toString();

export interface FailureFilter {
  metricId: string | undefined;
  status: FailureStatus | undefined;
}

/**
 * A status that does not exist filters nothing. A metric without a failure stays, because "no
 * failure of this metric" is an answer.
 */
export function readFailureFilter(params: URLSearchParams): FailureFilter {
  const status = params.get(STATUS_PARAM);
  return {
    metricId: params.get(METRIC_PARAM) ?? undefined,
    status: (Object.keys(failureStatuses) as FailureStatus[]).find((item) => item === status),
  };
}

export const filterFailures = (items: Failure[], { metricId, status }: FailureFilter): Failure[] =>
  items.filter(
    (item) =>
      (metricId === undefined || item.metric_id === metricId) &&
      (status === undefined || item.status === status),
  );

/** An empty value takes the parameter away. */
export function withParam(params: URLSearchParams, name: string, value: string): URLSearchParams {
  if (value) params.set(name, value);
  else params.delete(name);
  return params;
}
