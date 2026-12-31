import { useId } from "react";
import { useSearchParams } from "react-router";

import type { RetrievalOptions } from "../../api/proposed/retrieval";
import { CASE_PARAM } from "../../app/screens";
import { BASELINE_PARAM, CHALLENGER_PARAM, type Choice, QUERY_PARAM, withChoice } from "./choice";

interface ChoiceFormProps {
  options: RetrievalOptions;
  choice: Choice;
}

export function ChoiceForm({ options, choice }: ChoiceFormProps) {
  const id = useId();
  const [, setParams] = useSearchParams();
  const queries = options.cases.find((item) => item.case_id === choice.caseId)?.queries ?? [];
  const variants = options.variants.map(({ name }) => [name, name] as const);
  const fields = [
    {
      name: CASE_PARAM,
      label: "Case",
      value: choice.caseId,
      items: options.cases.map(({ case_id }) => [case_id, case_id] as const),
    },
    {
      name: QUERY_PARAM,
      label: "Query",
      value: choice.queryId,
      items: queries.map(({ query_id, text }) => [query_id, text] as const),
    },
    { name: BASELINE_PARAM, label: "Baseline", value: choice.baseline, items: variants },
    { name: CHALLENGER_PARAM, label: "Challenger", value: choice.challenger, items: variants },
  ];
  return (
    <div className="my-4 grid gap-4 compact:grid-cols-2 desktop:grid-cols-4">
      {fields.map(({ name, label, value, items }) => {
        const known = items.some(([item]) => item === value);
        return (
          <div key={name} className="min-w-0">
            <label htmlFor={`${id}-${name}`} className="mb-1 block text-secondary">
              {label}
            </label>
            <select
              id={`${id}-${name}`}
              value={known ? value : ""}
              onChange={(event) => {
                const chosen = event.target.value;
                setParams((current) => withChoice(current, name, chosen), {
                  preventScrollReset: true,
                  replace: true,
                });
              }}
              className="min-h-9 w-full rounded-sm border border-control bg-surface px-3 text-text pointer-coarse:min-h-11"
            >
              {!known && (
                <option value="" disabled>
                  Choose
                </option>
              )}
              {items.map(([item, text]) => (
                <option key={item} value={item}>
                  {text}
                </option>
              ))}
            </select>
          </div>
        );
      })}
    </div>
  );
}
