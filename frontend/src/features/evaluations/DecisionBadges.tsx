import type { EvaluationSummary } from "../../api/proposed/evaluations";
import { Badge } from "../../shared/ui/Badge";
import { gateStatuses, originLabels } from "./labels";

/** The decision never appears without saying if a candidate really ran. */
export function DecisionBadges({ status, origin }: Pick<EvaluationSummary, "status" | "origin">) {
  return (
    <span className="flex flex-wrap gap-2">
      <Badge tone={gateStatuses[status].tone}>{gateStatuses[status].label}</Badge>
      <Badge tone={origin === "simulated" ? "info" : "neutral"}>{originLabels[origin]}</Badge>
    </span>
  );
}
