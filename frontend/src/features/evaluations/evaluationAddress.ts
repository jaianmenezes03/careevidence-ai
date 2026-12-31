import type { GateStatus } from "../../api/proposed/evaluations";
import { gateStatuses } from "./labels";

// The evaluation and the filter live in the address, so a link shows the same thing.
export const EVALUATION_PARAM = "evaluation";
export const GATE_STATUS_PARAM = "gates";

/** A value in the address that does not exist filters nothing. */
export function readGateStatus(params: URLSearchParams): GateStatus | undefined {
  const value = params.get(GATE_STATUS_PARAM);
  return (Object.keys(gateStatuses) as GateStatus[]).find((status) => status === value);
}
