import type { FailureStatus } from "../../api/proposed/evaluationFailures";
import type { BadgeTone } from "../../shared/ui/Badge";

export const failureStatuses: Record<FailureStatus, { label: string; tone: BadgeTone }> = {
  success: { label: "Low score", tone: "warning" },
  error: { label: "Error, no score", tone: "danger" },
  skipped: { label: "Skipped, no score", tone: "neutral" },
};

/** The codes of the scorers of today. A new code is shown as it is, never hidden. */
export const reasonTexts: Partial<Record<string, string>> = {
  missed_abstention: "It answered when it had to abstain",
  needless_abstention: "It abstained when it could answer",
  candidate_failed: "The candidate failed to run",
  conflicting_claims: "The output says two things about the same requirement",
  malformed_json: "The output is not valid JSON",
  not_delivered: "The cited evidence was never delivered",
  not_retrieved: "The search did not find this evidence",
  not_yet_effective: "It was not in force yet on the date asked for",
  omitted: "The output left this requirement out",
  output_not_parsed: "Nobody could read the output",
  passages_not_reported: "The candidate did not say where its passages are",
  policy_not_named: "The output names no policy",
  ranked_after_k: "The search found it too far down the list",
  recorded_late: "It was recorded after the date asked for",
  revision_ended: "The policy revision had ended",
  revision_not_named: "The output names no policy revision",
  revision_not_started: "The policy revision had not started",
  schema_violation: "The output does not follow its schema",
  superseded: "A newer version was already in force",
  undated_revision: "The policy revision has no date",
  unknown_date: "The source has no date",
  unknown_policy: "The policy does not exist",
  unknown_requirement: "The requirement does not exist",
  unknown_revision: "The policy revision does not exist",
  unknown_source: "The source does not exist",
  wrong_hash: "The hash of the source is wrong",
  wrong_location: "The citation points to the wrong place",
  wrong_patient: "It belongs to another patient",
  wrong_policy: "The policy is not the one of the case",
  wrong_quote: "The quote is not in the source",
  wrong_scope: "It belongs to another tenant or patient",
  wrong_source: "The citation names the wrong source",
  wrong_status: "The status of the requirement is wrong",
  wrong_tenant: "It belongs to another tenant",
  wrong_version: "The version of the source is wrong",
};

export const failureReason = (code: string): string => reasonTexts[code] ?? "Reason of the scorer";
