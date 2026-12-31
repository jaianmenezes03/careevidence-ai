import type { Page } from "@playwright/test";

import type { AuditEvent } from "../src/api/proposed/audit";
import type { EvidenceGraph, GraphEdge, GraphNode } from "../src/api/proposed/evidenceGraph";
import type { KnownRunEvent, RunSnapshot, RunTask } from "../src/api/proposed/runEvents";
import type { RunUsage, UsageEvent } from "../src/api/proposed/usage";

// Generated and synthetic. Every item fits the contract, or the screen would refuse the answer.

const RUN_ID = "run_syn_fixture_review";
const CASE_ID = "case_syn_fixture_01";
const START = Date.parse("2026-01-19T10:20:00.000Z");
export const sizes = { events: 1_000, records: 200, calls: 500, accesses: 500 };

const range = (count: number) => Array.from({ length: count }, (_, index) => index);
const at = (seconds: number) => new Date(START + seconds * 1000).toISOString();

type Step = Pick<KnownRunEvent, "type" | "payload">;

/** Fifty tasks that start and end, and the sources that they found in between. */
function createRun(): { run: RunSnapshot; events: unknown[] } {
  const ids = range(50).map((index) => `task_${String(index)}`);
  const steps: Step[] = [
    { type: "run.status_changed", payload: { status: "RUNNING" } },
    ...ids.map((task_id) => ({
      type: "task.queued" as const,
      payload: { task_id, parent_task_id: null, role: task_id },
    })),
    ...ids.map((task_id) => ({
      type: "task.started" as const,
      payload: { task_id, attempt: 1 },
    })),
  ];
  const last: Step[] = [
    ...ids.map((task_id) => ({
      type: "task.finished" as const,
      payload: { task_id, attempt: 1, outcome: "SUCCEEDED" as const, reason_code: null },
    })),
    { type: "run.status_changed", payload: { status: "AWAITING_REVIEW" } },
  ];
  const sources: Step[] = range(sizes.events - steps.length - last.length).map((index) => ({
    type: "source.retrieved",
    payload: { evidence_id: `ev_syn_large_${String(index)}` },
  }));
  const events = [...steps, ...sources, ...last].map((step, index) => ({
    schema_version: "1.0",
    run_id: RUN_ID,
    event_id: `evt_syn_large_${String(index + 1)}`,
    sequence: index + 1,
    occurred_at: at(index + 1),
    ...step,
  }));
  const timeOf = (type: string, id: string) =>
    events.find(
      (event) => event.type === type && "task_id" in event.payload && event.payload.task_id === id,
    )?.occurred_at ?? at(0);
  const tasks = ids.map((task_id): RunTask => ({
    task_id,
    parent_task_id: null,
    role: task_id,
    status: "SUCCEEDED",
    attempts: [
      {
        attempt: 1,
        started_at: timeOf("task.started", task_id),
        ended_at: timeOf("task.finished", task_id),
        outcome: "SUCCEEDED",
        reason_code: null,
      },
    ],
  }));
  const run: RunSnapshot = {
    schema_version: "1.0",
    run_id: RUN_ID,
    case_id: CASE_ID,
    status: "AWAITING_REVIEW",
    cancel_requested: false,
    draft_revision: 0,
    tasks,
    last_sequence: events.length,
    observed_at: at(events.length),
  };
  return { run, events };
}

function createGraph(): EvidenceGraph {
  const requirements = range(19);
  const citations = range((sizes.records - 1 - requirements.length) / 2);
  const nodes: GraphNode[] = [
    { kind: "request", node_id: "request", reference: "ServiceRequest/sr-syn-large" },
    ...requirements.map((index): GraphNode => ({
      kind: "requirement",
      node_id: `requirement:${String(index)}`,
      requirement_id: `requirement-${String(index)}`,
      status: "PRESENT",
    })),
    ...citations.flatMap((index): GraphNode[] => [
      {
        kind: "evidence",
        node_id: `evidence:${String(index)}`,
        evidence_id: `ev_syn_large_${String(index)}`,
        quote: `Synthetic sentence number ${String(index)}`,
      },
      {
        kind: "source",
        node_id: `source:${String(index)}`,
        source_type: "document",
        reference: `doc_syn_large_${String(index)}`,
        title: `Synthetic report ${String(index)}`,
        in_case: true,
        version: "v1",
        recorded_at: at(index),
        effective_at: at(index),
      },
    ]),
  ];
  const edges: GraphEdge[] = [
    ...requirements.map((index): GraphEdge => ({
      edge_id: `requires:${String(index)}`,
      kind: "requires",
      from: "request",
      to: `requirement:${String(index)}`,
    })),
    ...citations.flatMap((index): GraphEdge[] => [
      {
        edge_id: `cites:${String(index)}`,
        kind: "cites",
        from: `requirement:${String(index % requirements.length)}`,
        to: `evidence:${String(index)}`,
        supported: true,
      },
      {
        edge_id: `quoted:${String(index)}`,
        kind: "quoted_from",
        from: `evidence:${String(index)}`,
        to: `source:${String(index)}`,
      },
    ]),
  ];
  return { run_id: RUN_ID, case_id: CASE_ID, draft_revision: 2, as_of: at(0), nodes, edges };
}

function createUsage(): RunUsage {
  const events = range(sizes.calls).map((index): UsageEvent => ({
    event_id: `usage_syn_large_${String(index)}`,
    call_id: `call_syn_large_${String(index)}`,
    retry_of: null,
    component: index % 2 === 0 ? "generator" : "verifier",
    route: "fixture-large",
    occurred_at: at(index),
    cached: false,
    input_tokens: 1_000 + index,
    output_tokens: 100,
    cost: { basis: "actual", amount_nanos: 1_000, currency: "USD" },
  }));
  const amount_nanos = 1_000 * events.length;
  return {
    run_id: RUN_ID,
    case_id: CASE_ID,
    run_status: "AWAITING_REVIEW",
    observed_at: at(events.length),
    pricing_version: null,
    events,
    totals: [{ currency: "USD", basis: "actual", amount_nanos, calls: events.length }],
    unknown_calls: 0,
  };
}

const createAudit = () =>
  range(sizes.accesses).map((index): AuditEvent => ({
    audit_id: `aud_syn_large_${String(index)}`,
    created_at: at(sizes.accesses - index),
    actor_id: "actor_syn_large",
    action: "evidence.read",
    resource_ref: `ev_syn_large_${String(index)}`,
    outcome: "allowed",
    reason: null,
    correlation_id: `req_syn_large_${String(index)}`,
  }));

/** Answers with the large sets in place of the fixtures of one run. Call it before opening a page. */
export async function serveLargeData(page: Page) {
  await page.addInitScript(
    ({ run, events, graph, usage, accesses, base }) => {
      const pageOf = (query: URLSearchParams) => {
        const last = Number(query.get("after") ?? 0);
        return { items: events.slice(last, last + 200), has_more: last + 200 < events.length };
      };
      const auditOf = (query: URLSearchParams) => {
        const cursor = query.get("after");
        const first = accesses.findIndex(({ audit_id }) => audit_id === cursor) + 1;
        const items = accesses.slice(first, first + Number(query.get("limit")));
        const hasMore = first + items.length < accesses.length;
        const next_after = hasMore ? items.at(-1)?.audit_id : null;
        return { run_id: run.run_id, items, next_after };
      };
      const answers: Record<string, (query: URLSearchParams) => unknown> = {
        [base]: () => run,
        [`${base}/events`]: pageOf,
        [`${base}/evidence-graph`]: () => graph,
        [`${base}/usage`]: () => usage,
        [`${base}/audit-events`]: auditOf,
      };
      const original = window.fetch.bind(window);
      window.fetch = async (input, init) => {
        const request = new Request(input, init);
        const { pathname, searchParams } = new URL(request.url);
        const answer = answers[pathname];
        // The stream has nothing new to send.
        const isStream = request.headers.get("Accept") === "text/event-stream";
        return answer && !isStream ? Response.json(answer(searchParams)) : original(input, init);
      };
    },
    {
      ...createRun(),
      graph: createGraph(),
      usage: createUsage(),
      accesses: createAudit(),
      base: `/v1/runs/${RUN_ID}`,
    },
  );
}
