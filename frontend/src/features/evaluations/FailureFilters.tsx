import { useId } from "react";
import { useSearchParams } from "react-router";

import type { Failure } from "../../api/proposed/evaluationFailures";
import { type FailureFilter, METRIC_PARAM, STATUS_PARAM, withParam } from "./failureAddress";
import { failureStatuses } from "./failureLabels";

interface FailureFiltersProps {
  items: Failure[];
  filter: FailureFilter;
}

export function FailureFilters({ items, filter }: FailureFiltersProps) {
  const id = useId();
  const [, setParams] = useSearchParams();
  // The metric of the address is always in the list, even without a failure.
  const metrics = new Set([
    ...items.map((item) => item.metric_id),
    ...(filter.metricId === undefined ? [] : [filter.metricId]),
  ]);
  const fields = [
    {
      name: METRIC_PARAM,
      label: "Metric",
      every: "Every metric",
      value: filter.metricId,
      options: [...metrics].sort().map((metric) => [metric, metric] as const),
    },
    {
      name: STATUS_PARAM,
      label: "Kind of failure",
      every: "Every kind",
      value: filter.status,
      options: Object.entries(failureStatuses).map(([value, { label }]) => [value, label] as const),
    },
  ];
  return (
    <div className="my-4 grid gap-4 compact:grid-cols-2">
      {fields.map(({ name, label, every, value, options }) => (
        <div key={name} className="min-w-0">
          <label htmlFor={`${id}-${name}`} className="mb-1 block text-secondary">
            {label}
          </label>
          <select
            id={`${id}-${name}`}
            value={value ?? ""}
            onChange={(event) => {
              const chosen = event.target.value;
              setParams((current) => withParam(current, name, chosen), {
                preventScrollReset: true,
                replace: true,
              });
            }}
            className="min-h-9 w-full rounded-sm border border-control bg-surface px-3 text-text pointer-coarse:min-h-11"
          >
            <option value="">{every}</option>
            {options.map(([item, text]) => (
              <option key={item} value={item}>
                {text}
              </option>
            ))}
          </select>
        </div>
      ))}
    </div>
  );
}
