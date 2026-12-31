import type { AuditEvent, AuditPage } from "../api/proposed/audit";
import type { RunSnapshot } from "../api/proposed/runEvents";
import { after } from "./caseRuns";
import { fixtureDraft } from "./drafts";

// Hand-written and illustrative: nobody read anything. The actions and outcomes are those that the
// backend records today. The reasons are those of its tool gateway.

const START = "2026-01-19T10:25:00.000Z";
const REVIEWER = "actor_syn_fixture_reviewer";

type Read = Pick<AuditEvent, "action" | "resource_ref"> &
  Partial<Pick<AuditEvent, "actor_id" | "outcome" | "reason">>;

const citation = (name: string): Read => ({
  action: "evidence.read",
  resource_ref: `ev_syn_fixture_${name}`,
});
const original = (version: string): Read => ({
  action: "document.read_content",
  resource_ref: `doc_syn_fixture_form/${version}`,
});

/** The oldest first, 20 seconds apart. Two pages, with a denied read and an invalid one. */
const reads: Read[] = [
  citation("form"),
  original("v2"),
  citation("signature"),
  original("v2"),
  {
    ...citation("form"),
    actor_id: "actor_syn_fixture_other",
    outcome: "denied",
    reason: "patient_scope",
  },
  citation("date_form"),
  citation("date_record"),
  citation("date_form_v1"),
  original("v1"),
  { ...citation("unreadable"), outcome: "invalid" },
  citation("coverage"),
  citation("policy"),
];

const reviewEvents: AuditEvent[] = reads
  .map((read, index) => {
    const number = String(index + 1).padStart(2, "0");
    return {
      audit_id: `aud_syn_${number}`,
      created_at: after(START, index * 20),
      actor_id: REVIEWER,
      outcome: "allowed" as const,
      reason: null,
      correlation_id: `req_syn_${number}`,
      ...read,
    };
  })
  .reverse();

/** The page proposed to the backend. A run without events here has none recorded. */
export function auditPageOf({ run_id }: RunSnapshot, query: URLSearchParams): AuditPage {
  const [action, outcome, cursor] = ["action", "outcome", "after"].map((name) => query.get(name));
  const events = (run_id === fixtureDraft.run_id ? reviewEvents : []).filter(
    (event) => (!action || event.action === action) && (!outcome || event.outcome === outcome),
  );
  const start = cursor ? events.findIndex(({ audit_id }) => audit_id === cursor) + 1 : 0;
  const items = events.slice(start, start + Number(query.get("limit")));
  const hasMore = start + items.length < events.length;
  return { run_id, items, next_after: hasMore ? (items.at(-1)?.audit_id ?? null) : null };
}
