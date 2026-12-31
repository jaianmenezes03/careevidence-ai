import type { Evaluation, Gate } from "../../api/proposed/evaluations";
import { Badge } from "../../shared/ui/Badge";
import { CheckTable } from "./CheckTable";
import { gateStatuses, reasonTexts } from "./labels";

interface GateCardProps {
  gate: Gate;
  directions: Evaluation["directions"];
}

/** One gate. What nobody measures is as visible as what was measured. */
export function GateCard({ gate, directions }: GateCardProps) {
  const { gate_id: id, severity, required, status, reasons, checks, not_covered: missing } = gate;
  return (
    <>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h3>{id}</h3>
        <Badge tone={gateStatuses[status].tone}>{gateStatuses[status].label}</Badge>
      </div>
      <p className="text-secondary">
        {severity === "hard" ? "Hard gate: accepts no error" : "Quality gate: accepts a mean"}
        {!required && ". It does not block a release"}
      </p>
      {reasons.length > 0 && (
        <p className="mt-1">{reasons.map((reason) => reasonTexts[reason]).join(". ")}.</p>
      )}
      {checks.length > 0 && <CheckTable gateId={id} checks={checks} directions={directions} />}
      {missing.length > 0 && (
        <>
          <h4 className="mt-3 font-medium">Not measured yet</h4>
          <ul className="list-disc pl-5">
            {missing.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}
