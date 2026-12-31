import { http, HttpResponse } from "msw";

import type {
  Case,
  CasePage,
  Queue,
  RequirementCounts,
  RunAccepted,
  RunStatus,
} from "../api/cases";
import { fixtureCases } from "./cases";
import { createStartRunHandlers, problem } from "./handlers";

type Work = [
  status: RunStatus | null,
  requirements: RequirementCounts | null,
  documents: number,
  updated: string,
  runId: string | null,
  draftRunId: string | null,
];

const counts = (
  present: number,
  missing: number,
  contradictory: number,
  unverified: number,
): RequirementCounts => ({ present, missing, contradictory, unverified });

// Hand-written and illustrative, in the order of fixtureCases.
const work: Work[] = [
  [
    "AWAITING_REVIEW",
    counts(4, 1, 1, 0),
    3,
    "2026-01-19T10:24:00Z",
    "run_syn_fixture_review",
    "run_syn_fixture_review",
  ],
  [null, null, 2, "2026-01-15T12:00:00Z", null, null],
  ["RUNNING", null, 4, "2026-01-19T11:05:00Z", "run_syn_fixture_case_03", null],
  [
    "AWAITING_REVIEW",
    counts(5, 0, 0, 0),
    5,
    "2026-01-18T16:37:00Z",
    "run_syn_fixture_case_04",
    "run_syn_fixture_case_04",
  ],
  [
    "FINALIZED",
    counts(6, 0, 0, 0),
    6,
    "2026-01-17T13:20:00Z",
    "run_syn_fixture_case_05",
    "run_syn_fixture_case_05",
  ],
  ["FAILED", null, 1, "2026-01-18T09:58:00Z", "run_syn_fixture_case_06", null],
  ["QUEUED", null, 2, "2026-01-19T11:12:00Z", "run_syn_fixture_case_07", null],
  [
    "AWAITING_REVIEW",
    counts(4, 0, 0, 1),
    3,
    "2026-01-16T17:06:00Z",
    "run_syn_fixture_case_08",
    "run_syn_fixture_case_08",
  ],
];

/** The rule of the backend: every case is in exactly one queue. */
function queueOf({ run_status, requirements }: Case): Queue {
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

/**
 * The case endpoints of the real API, except the sorting and the pages: there are few cases.
 * "statuses" has the status of each run that changed after the page was loaded.
 */
export function createWorklistHandlers(
  statuses = new Map<string, RunStatus>(),
  onRunAccepted: (run: RunAccepted) => void = () => undefined,
) {
  const cases = new Map<string, Case>();
  work.forEach(
    (
      [run_status, requirements, document_count, updated_at, latest_run_id, draft_run_id],
      index,
    ) => {
      const base = fixtureCases[index];
      if (!base) throw new Error("More work than fixture cases");
      cases.set(base.case_id, {
        ...base,
        run_status,
        requirements,
        document_count,
        updated_at,
        latest_run_id,
        draft_run_id,
      });
    },
  );
  const current = (item: Case): Case => ({
    ...item,
    run_status: statuses.get(item.latest_run_id ?? "") ?? item.run_status,
  });

  return [
    http.get("*/v1/cases", ({ request }) => {
      const query = new URL(request.url).searchParams;
      const queue = query.get("queue");
      const policy = query.get("policy_family");
      const all = [...cases.values()].map(current);
      const inPolicy = all.filter((item) => !policy || item.policy_family === policy);
      const total = (wanted: Queue) => inPolicy.filter((item) => queueOf(item) === wanted).length;
      const items = inPolicy
        .filter((item) => !queue || queueOf(item) === queue)
        .sort((a, b) => b.updated_at.localeCompare(a.updated_at));
      const body: CasePage = {
        items,
        count: items.length,
        next_after: null,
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
      return found
        ? HttpResponse.json(current(found))
        : problem(404, "Not Found", "Case not found.");
    }),
    ...createStartRunHandlers((run) => {
      onRunAccepted(run);
      const found = cases.get(run.case_id);
      if (!found) return;
      cases.set(run.case_id, {
        ...found,
        latest_run_id: run.run_id,
        run_status: "QUEUED",
        requirements: null,
        updated_at: new Date().toISOString(),
      });
    }),
  ];
}
