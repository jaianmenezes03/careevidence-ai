import { useId } from "react";
import { useSearchParams } from "react-router";

import type { AuditFilter } from "../../api/audit";
import { ACTION_PARAM, OUTCOME_PARAM, outcomeLabels } from "./auditAddress";
import { describeCode } from "./labels";

/** The reads that can name a run. */
const knownActions = [
  "evidence.read",
  "document.read_content",
  "document.list_versions",
  "document.compare_versions",
  "case_graph.read",
  "run_audit.read",
];

interface AuditFiltersProps {
  filter: AuditFilter;
  /** Actions on screen, which can be newer than the known ones. */
  actions: string[];
}

export function AuditFilters({ filter, actions }: AuditFiltersProps) {
  const id = useId();
  const [, setParams] = useSearchParams();
  const choices = new Set([...knownActions, ...actions, ...(filter.action ? [filter.action] : [])]);
  const fields = [
    {
      name: ACTION_PARAM,
      label: "Action",
      every: "Every action",
      value: filter.action,
      options: [...choices].map((action) => [action, describeCode(action)] as const),
    },
    {
      name: OUTCOME_PARAM,
      label: "Outcome",
      every: "Every outcome",
      value: filter.outcome,
      options: Object.entries(outcomeLabels),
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
            onChange={({ target }) => {
              setParams(
                (current) => {
                  if (target.value) current.set(name, target.value);
                  else current.delete(name);
                  return current;
                },
                { preventScrollReset: true, replace: true },
              );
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
