import { http, HttpResponse } from "msw";

import type { RunAccepted, RunRequest } from "../api/cases";
import type { ProblemDetails } from "../api/errors";
import { fixtureCases } from "./cases";

export function problem(status: number, title: string, detail: string) {
  const body: ProblemDetails = {
    type: `https://careevidence.local/problems/fixture-${String(status)}`,
    title,
    status,
    detail,
    trace_id: "req_fixture",
  };
  return HttpResponse.json(body, {
    status,
    headers: { "Content-Type": "application/problem+json" },
  });
}

const findCase = (id: unknown) => fixtureCases.find((candidate) => candidate.case_id === id);

/** The start of a run, with the same rules as the real API. */
export function createStartRunHandlers(
  onRunAccepted: (run: RunAccepted) => void = () => undefined,
) {
  const runs = new Map<string, { fingerprint: string; run: RunAccepted }>();
  return [
    http.post("*/v1/cases/:caseId/runs", async ({ params, request }) => {
      const key = request.headers.get("Idempotency-Key")?.trim();
      if (!key) {
        return problem(422, "Unprocessable Entity", "Idempotency-Key header is required.");
      }
      const found = findCase(params.caseId);
      if (!found) return problem(404, "Not Found", "Case not found.");
      const body = (await request.json()) as RunRequest;
      const slot = `${found.case_id}:${key}`;
      const fingerprint = JSON.stringify([body.policy_id, body.as_of, body.configuration_id]);
      const existing = runs.get(slot);
      if (existing && existing.fingerprint !== fingerprint) {
        return problem(409, "Conflict", "Idempotency-Key already used with another request.");
      }
      const run: RunAccepted = existing?.run ?? {
        ...body,
        run_id: `run_syn_fixture_${String(runs.size + 1)}`,
        case_id: found.case_id,
        status: "QUEUED",
        draft_revision: 0,
        trace_id: "req_fixture",
        warnings: ["Synthetic documentation workflow; human review required."],
      };
      runs.set(slot, { fingerprint, run });
      if (!existing) onRunAccepted(run);
      return HttpResponse.json(run, { status: 202 });
    }),
  ];
}
