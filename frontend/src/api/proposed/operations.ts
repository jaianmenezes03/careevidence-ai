// Endpoints the screens need and the backend does not have yet (docs/frontend/api-gaps.md).
// Nothing here may be called in the live build. operations.test.ts fails when one of them
// appears in the real OpenAPI, so it moves to the generated client.
export const proposedOperations = [
  { gap: "GAP-14", method: "get", path: "/v1/runs/{run_id}" },
  { gap: "GAP-22", method: "get", path: "/v1/runs/{run_id}/draft" },
  { gap: "GAP-23", method: "post", path: "/v1/runs/{run_id}/review" },
  { gap: "GAP-24", method: "get", path: "/v1/runs/{run_id}/export" },
  { gap: "GAP-32", method: "get", path: "/v1/admin/indexes" },
  { gap: "GAP-40", method: "get", path: "/v1/runs/{run_id}/events" },
  { gap: "GAP-41", method: "post", path: "/v1/runs/{run_id}/cancel" },
  { gap: "GAP-50", method: "post", path: "/v1/sandbox/runs" },
  { gap: "GAP-60", method: "get", path: "/v1/evaluations" },
  { gap: "GAP-60", method: "get", path: "/v1/evaluations/{eval_id}" },
  { gap: "GAP-60", method: "get", path: "/v1/evaluations/{eval_id}/comparison" },
  { gap: "GAP-60", method: "get", path: "/v1/evaluations/{eval_id}/failures" },
  { gap: "GAP-70", method: "get", path: "/v1/runs/{run_id}/usage" },
  { gap: "GAP-70", method: "get", path: "/v1/ops/usage" },
  { gap: "GAP-80", method: "get", path: "/v1/runs/{run_id}/permissions" },
  { gap: "GAP-81", method: "get", path: "/v1/runs/{run_id}/audit-events" },
] as const;

/**
 * In the real OpenAPI, but their screens still use the proposed client, so the live build does not
 * call them. An endpoint leaves this list when its screen moves to the generated client.
 */
export const waitingOperations = [
  { gap: "GAP-30", method: "get", path: "/v1/runs/{run_id}/evidence-graph" },
  { gap: "GAP-51", method: "get", path: "/v1/sandbox/retrieval" },
  { gap: "GAP-51", method: "get", path: "/v1/sandbox/retrieval/result" },
] as const;
