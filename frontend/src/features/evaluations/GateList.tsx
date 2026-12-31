import { useSearchParams } from "react-router";

import type { Decision, Evaluation } from "../../api/proposed/evaluations";
import { GATE_STATUS_PARAM, readGateStatus } from "./evaluationAddress";
import { GateCard } from "./GateCard";
import { gateStatuses } from "./labels";

interface GateListProps {
  decision: Decision;
  directions: Evaluation["directions"];
}

/** Every gate in the order of the server, which puts the hard ones first. */
export function GateList({ decision, directions }: GateListProps) {
  const [params, setParams] = useSearchParams();
  const status = readGateStatus(params);
  const { gates } = decision;
  const visible = status ? gates.filter((gate) => gate.status === status) : gates;
  return (
    <section aria-labelledby="gates">
      <h2 id="gates">Gates</h2>
      <label className="my-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-secondary">
        Gate status
        <select
          value={status ?? ""}
          onChange={(event) => {
            const chosen = event.target.value;
            setParams(
              (current) => {
                if (chosen) current.set(GATE_STATUS_PARAM, chosen);
                else current.delete(GATE_STATUS_PARAM);
                return current;
              },
              { preventScrollReset: true, replace: true },
            );
          }}
          className="min-h-9 max-w-full rounded-sm border border-control bg-surface px-3 text-text pointer-coarse:min-h-11"
        >
          <option value="">Every status</option>
          {Object.entries(gateStatuses).map(([value, { label }]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <p role="status" className="mb-4 text-secondary">
        {visible.length} of {gates.length} gates
      </p>
      <ul aria-label="Gates" className="flex flex-col gap-6">
        {visible.map((gate) => (
          <li key={gate.gate_id} className="border-t border-line pt-4">
            <GateCard gate={gate} directions={directions} />
          </li>
        ))}
      </ul>
    </section>
  );
}
