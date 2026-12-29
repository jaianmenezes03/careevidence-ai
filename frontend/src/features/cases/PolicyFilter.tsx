import { useSearchParams } from "react-router";

import { POLICY_PARAM, withParam } from "./filters";

interface PolicyFilterProps {
  current: string | undefined;
  families: string[];
}

export function PolicyFilter({ current, families }: PolicyFilterProps) {
  const [, setParams] = useSearchParams();
  // A family that came from the address stays visible even when the list does not have it.
  const options = [...new Set([...families, ...(current ? [current] : [])])].sort();
  return (
    <label className="flex flex-wrap items-center gap-x-3 gap-y-1 text-secondary">
      Policy family
      <select
        value={current ?? ""}
        onChange={(event) => {
          const { value } = event.target;
          setParams((params) => withParam(params, POLICY_PARAM, value), {
            preventScrollReset: true,
          });
        }}
        className="min-h-9 max-w-full rounded-sm border border-control bg-surface px-3 text-text pointer-coarse:min-h-11"
      >
        <option value="">All policy families</option>
        {options.map((family) => (
          <option key={family} value={family}>
            {family}
          </option>
        ))}
      </select>
    </label>
  );
}
