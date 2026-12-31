import type { Failure } from "../api/proposed/evaluationFailures";

// The results that lowered a score in the files that gave the decisions of evaluations.ts. The IDs
// of the results are hand-written. Metrics of a whole set have no case, so they are not here.

const answered = { case_id: "case_gate_answered", query_id: null, seed: 7, repetition: 1 };
const policyGap = { ...answered, case_id: "case_gate_policy_gap" };

const lateContext: Failure[] = [
  {
    ...answered,
    result_id: "result_syn_fixture_late_context",
    metric_id: "temporal.context_validity",
    direction: "higher",
    status: "success",
    value: 0.5,
    numerator: 1,
    denominator: 2,
    findings: [{ reason_code: "recorded_late", item_id: "context/doc_late" }],
  },
];

const notParsed = (metricId: string, direction: Failure["direction"]): Failure => ({
  ...policyGap,
  result_id: `result_syn_fixture_partial_${metricId}`,
  metric_id: metricId,
  direction,
  status: "error",
  value: null,
  reason_code: "output_not_parsed",
});

const partial: Failure[] = [
  {
    ...policyGap,
    result_id: "result_syn_fixture_partial_schema",
    metric_id: "schema.validity",
    direction: "higher",
    status: "success",
    value: 0,
    numerator: null,
    denominator: null,
    findings: [{ reason_code: "malformed_json", item_id: "output" }],
  },
  {
    ...answered,
    result_id: "result_syn_fixture_partial_recall",
    metric_id: "retrieval.recall_at_k",
    direction: "higher",
    status: "success",
    value: 0.5,
    numerator: 1,
    denominator: 2,
    findings: [{ reason_code: "not_retrieved", item_id: "need_syn_fixture_2" }],
  },
  notParsed("citation.validity", "higher"),
  notParsed("temporal.validity", "higher"),
  notParsed("temporal.policy_applicability", "higher"),
  notParsed("abstention.missed", "lower"),
];

/** By evaluation. One that is not here has no failure. */
export const fixtureFailures: Partial<Record<string, Failure[]>> = {
  eval_syn_fixture_late_context: lateContext,
  eval_syn_fixture_partial: partial,
};
