import { useSearchParams } from "react-router";

import { requirementStatuses } from "../../shared/requirementStatuses";
import { readFilter, RELATION_PARAM, STATUS_PARAM, withValue } from "./mapAddress";
import { relationLabels } from "./relations";

export function RelationFilters() {
  const [params, setParams] = useSearchParams();
  const { kind, status } = readFilter(params);
  const filters = [
    {
      name: RELATION_PARAM,
      label: "Relation",
      all: "All relations",
      value: kind,
      options: Object.entries(relationLabels),
    },
    {
      name: STATUS_PARAM,
      label: "Requirement status",
      all: "Every status",
      value: status,
      options: Object.entries(requirementStatuses).map(([value, { label }]) => [value, label]),
    },
  ];
  return (
    <div className="my-3 flex flex-wrap gap-x-6 gap-y-3">
      {filters.map(({ name, label, all, value, options }) => (
        <label key={name} className="flex flex-wrap items-center gap-x-3 gap-y-1 text-secondary">
          {label}
          <select
            value={value ?? ""}
            onChange={(event) => {
              const chosen = event.target.value;
              setParams((current) => withValue(current, name, chosen), {
                preventScrollReset: true,
                replace: true,
              });
            }}
            className="min-h-9 max-w-full rounded-sm border border-control bg-surface px-3 text-text pointer-coarse:min-h-11"
          >
            <option value="">{all}</option>
            {options.map(([option, text]) => (
              <option key={option} value={option}>
                {text}
              </option>
            ))}
          </select>
        </label>
      ))}
    </div>
  );
}
