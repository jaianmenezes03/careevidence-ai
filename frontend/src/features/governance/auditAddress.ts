import {
  auditCodeSchema,
  type AuditFilter,
  type AuditOutcome,
  auditOutcomes,
} from "../../api/proposed/audit";

export const ACTION_PARAM = "action";
export const OUTCOME_PARAM = "outcome";

/** A value that cannot be a filter shows every event, and the filter says so. */
export function readAuditFilter(params: URLSearchParams): AuditFilter {
  const action = auditCodeSchema.safeParse(params.get(ACTION_PARAM));
  const outcome = auditOutcomes.find((item) => item === params.get(OUTCOME_PARAM));
  return { ...(action.success && { action: action.data }), ...(outcome && { outcome }) };
}

export const outcomeLabels: Record<AuditOutcome, string> = {
  allowed: "Allowed",
  denied: "Denied",
  invalid: "Invalid record",
};
