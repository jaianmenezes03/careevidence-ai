import type { Queue, WorklistFilters } from "../../api/proposed/worklist";

export const QUEUE_PARAM = "queue";
export const POLICY_PARAM = "policy";

export const queueLabels: Record<Queue, string> = {
  needs_run: "Needs a run",
  running: "Running",
  needs_evidence: "Needs evidence",
  awaiting_review: "Awaiting review",
  closed: "Closed",
};

export const queues = Object.keys(queueLabels) as Queue[];

/** The filters live in the address. An unknown queue there is ignored. */
export function readFilters(params: URLSearchParams): WorklistFilters {
  const queue = queues.find((name) => name === params.get(QUEUE_PARAM));
  const policy = params.get(POLICY_PARAM);
  return { ...(queue && { queue }), ...(policy && { policy_family: policy }) };
}

/** The same address with one part changed, or removed when there is no value. */
export function withParam(params: URLSearchParams, name: string, value?: string): URLSearchParams {
  const next = new URLSearchParams(params);
  if (value) next.set(name, value);
  else next.delete(name);
  return next;
}
