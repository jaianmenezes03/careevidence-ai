import { useQueries } from "@tanstack/react-query";
import { useSearchParams } from "react-router";

import { useApi } from "../../api/ApiContext";
import { draftQueries } from "../../api/proposed/draftQueries";
import type { DraftsApi } from "../../api/proposed/drafts";
import { QueryView } from "../../shared/QueryView";
import { Badge } from "../../shared/ui/Badge";
import { ComparisonTable } from "./ComparisonTable";
import { type Comparison, type EvidencePair, withCitation, withComparison } from "./selection";

interface ComparisonPanelProps {
  api: DraftsApi;
  comparison: Comparison;
}

/** Two citations of one requirement. It shows what each source says, never which one is right. */
export function ComparisonPanel({ api, comparison }: ComparisonPanelProps) {
  const { requirement, pair } = comparison;
  const ids = requirement.evidence_ids;
  const { workspaceId } = useApi();
  const [, setParams] = useSearchParams();
  const queries = useQueries({
    queries: ids.map((id) => draftQueries.evidence(api, workspaceId, id)),
  });
  const queryOf = (id: string) => queries[ids.indexOf(id)];
  const nameOf = (id: string) => {
    const evidence = queryOf(id)?.data;
    const name = evidence ? `${evidence.source_title}, version ${evidence.source_version}` : id;
    return `${String(ids.indexOf(id) + 1)}. ${name}`;
  };

  const [left, right] = pair.map(queryOf);
  // Half a comparison could look like an agreement, so both sides are needed.
  const incomplete = [left, right].find((query) => query && (query.error ?? !query.data));

  const choose = (next: EvidencePair) => {
    setParams((current) => withComparison(current, next), { preventScrollReset: true });
  };

  return (
    <div className="flex flex-col gap-4">
      <p className="break-words text-secondary">
        Requirement {requirement.requirement_id}. This page does not say which source is right.
      </p>
      {ids.length > 2 && (
        <div className="grid grid-cols-2 gap-3">
          <SideSelect
            label="First source"
            value={pair[0]}
            options={ids.filter((id) => id !== pair[1])}
            nameOf={nameOf}
            onChange={(id) => {
              choose([id, pair[1]]);
            }}
          />
          <SideSelect
            label="Second source"
            value={pair[1]}
            options={ids.filter((id) => id !== pair[0])}
            nameOf={nameOf}
            onChange={(id) => {
              choose([pair[0], id]);
            }}
          />
        </div>
      )}
      {incomplete ? (
        <div>
          {incomplete.error && (
            <p className="mb-2">
              <Badge tone="warning">Unverified citation</Badge>
            </p>
          )}
          <QueryView query={incomplete} subject="citation">
            {() => null}
          </QueryView>
        </div>
      ) : (
        left?.data &&
        right?.data && (
          <ComparisonTable
            sides={[left.data, right.data]}
            onShow={(id) => {
              setParams((current) => withCitation(current, id), { preventScrollReset: true });
              // The button is gone with the comparison. In a drawer, the drawer keeps the focus.
              document.getElementById("source")?.focus();
            }}
          />
        )
      )}
    </div>
  );
}

interface SideSelectProps {
  label: string;
  value: string;
  options: string[];
  nameOf: (id: string) => string;
  onChange: (id: string) => void;
}

function SideSelect({ label, value, options, nameOf, onChange }: SideSelectProps) {
  return (
    <label className="flex min-w-0 flex-col gap-1 text-secondary">
      {label}
      <select
        value={value}
        onChange={(event) => {
          onChange(event.target.value);
        }}
        className="min-h-9 w-full rounded-sm border border-control bg-surface px-3 text-text pointer-coarse:min-h-11"
      >
        {options.map((id) => (
          <option key={id} value={id}>
            {nameOf(id)}
          </option>
        ))}
      </select>
    </label>
  );
}
