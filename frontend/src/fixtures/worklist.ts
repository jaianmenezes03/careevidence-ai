import { http, HttpResponse } from "msw";

import type {
  Queue,
  RequirementCounts,
  RunStatus,
  Worklist,
  WorklistCase,
} from "../api/proposed/worklist";
import { fixtureCases } from "./cases";
import { createHandlers, problem } from "./handlers";

type Work = [
  status: RunStatus | null,
  requirements: RequirementCounts | null,
  documents: number,
  updated: string,
];

const counts = (
  present: number,
  missing: number,
  contradictory: number,
  unverified: number,
): RequirementCounts => ({ present, missing, contradictory, unverified });

// Hand-written and illustrative, in the order of fixtureCases.
const work: Work[] = [
  ["AWAITING_REVIEW", counts(4, 1, 1, 0), 3, "2026-01-19T10:24:00Z"],
  [null, null, 2, "2026-01-15T12:00:00Z"],
  ["RUNNING", null, 4, "2026-01-19T11:05:00Z"],
  ["AWAITING_REVIEW", counts(5, 0, 0, 0), 5, "2026-01-18T16:37:00Z"],
  ["FINALIZED", counts(6, 0, 0, 0), 6, "2026-01-17T13:20:00Z"],
  ["FAILED", null, 1, "2026-01-18T09:58:00Z"],
  ["QUEUED", null, 2, "2026-01-19T11:12:00Z"],
  ["AWAITING_REVIEW", counts(4, 0, 0, 1), 3, "2026-01-16T17:06:00Z"],
];

/** The rule proposed to the backend: every case is in exactly one queue. */
function queueOf({ run_status, requirements }: WorklistCase): Queue {
  switch (run_status) {
    case null:
    case "FAILED":
    case "CANCELLED":
      return "needs_run";
    case "QUEUED":
    case "RUNNING":
      return "running";
    case "FINALIZED":
    case "REJECTED":
      return "closed";
    case "AWAITING_REVIEW":
      return requirements && requirements.missing + requirements.contradictory > 0
        ? "needs_evidence"
        : "awaiting_review";
  }
}

/** The handlers of the real endpoints, with the proposed fields and filters in front. */
export function createWorklistHandlers() {
  const cases = new Map<string, WorklistCase>();
  work.forEach(([run_status, requirements, document_count, updated_at], index) => {
    const base = fixtureCases[index];
    if (!base) throw new Error("More work than fixture cases");
    cases.set(base.case_id, { ...base, run_status, requirements, document_count, updated_at });
  });

  return [
    http.get("*/v1/cases", ({ request }) => {
      const query = new URL(request.url).searchParams;
      const queue = query.get("queue");
      const policy = query.get("policy_family");
      const all = [...cases.values()];
      const inPolicy = all.filter((item) => !policy || item.policy_family === policy);
      const total = (wanted: Queue) => inPolicy.filter((item) => queueOf(item) === wanted).length;
      const body: Worklist = {
        items: inPolicy
          .filter((item) => !queue || queueOf(item) === queue)
          .sort((a, b) => b.updated_at.localeCompare(a.updated_at)),
        totals: {
          all: inPolicy.length,
          needs_run: total("needs_run"),
          running: total("running"),
          needs_evidence: total("needs_evidence"),
          awaiting_review: total("awaiting_review"),
          closed: total("closed"),
        },
        policy_families: [...new Set(all.map((item) => item.policy_family))].sort(),
      };
      return HttpResponse.json(body);
    }),
    http.get("*/v1/cases/:caseId", ({ params }) => {
      const found = cases.get(String(params.caseId));
      return found ? HttpResponse.json(found) : problem(404, "Not Found", "Case not found.");
    }),
    ...createHandlers((run) => {
      const found = cases.get(run.case_id);
      if (!found) return;
      cases.set(run.case_id, {
        ...found,
        run_status: "QUEUED",
        requirements: null,
        updated_at: new Date().toISOString(),
      });
    }),
  ];
}
