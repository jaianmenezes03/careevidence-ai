import {
  type KnownRunEvent,
  parseRunEvent,
  type Recording,
  type RunSnapshot,
} from "../api/proposed/runEvents";
import { fixtureDraft } from "./drafts";

// Hand-written and illustrative: the run that made the draft of case 01. The times are not
// measurements. Retrieval runs twice, and two tasks overlap. The first draft and its correction are
// left out, so the only draft here already has the revision that the review shows.
const RUN_ID = fixtureDraft.run_id;

/** The run before its first event. */
export const recordedStart: RunSnapshot = {
  schema_version: "1.0",
  run_id: RUN_ID,
  case_id: fixtureDraft.case_id,
  status: "QUEUED",
  cancel_requested: false,
  draft_revision: 0,
  tasks: [],
  last_sequence: 0,
  observed_at: "2026-01-19T10:20:00.000Z",
};

type Step = KnownRunEvent extends infer Event
  ? Event extends KnownRunEvent
    ? [seconds: number, type: Event["type"], payload: Event["payload"]]
    : never
  : never;

const queued = (seconds: number, task_id: string, parent_task_id: string | null = "run"): Step => [
  seconds,
  "task.queued",
  { task_id, parent_task_id, role: task_id },
];
const started = (seconds: number, task_id: string, attempt = 1): Step => [
  seconds,
  "task.started",
  { task_id, attempt },
];
const succeeded = (seconds: number, task_id: string, attempt = 1): Step => [
  seconds,
  "task.finished",
  { task_id, attempt, outcome: "SUCCEEDED", reason_code: null },
];

const evidenceIds = fixtureDraft.requirements.flatMap((requirement) => requirement.evidence_ids);

const steps: Step[] = [
  [0.1, "run.status_changed", { status: "RUNNING" }],
  queued(0.1, "run", null),
  started(0.2, "run"),
  queued(0.2, "context"),
  queued(0.2, "policy"),
  queued(0.2, "retrieval"),
  queued(0.2, "verification"),
  queued(0.2, "correction"),
  started(0.3, "context"),
  succeeded(1.4, "context"),
  started(1.4, "policy"),
  succeeded(2.6, "policy"),
  started(2.6, "retrieval"),
  [
    3.4,
    "task.retry_scheduled",
    { task_id: "retrieval", attempt: 1, reason_code: "dependency_timeout" },
  ],
  started(4.4, "retrieval", 2),
  ...evidenceIds.map((evidence_id, index): Step => [
    4.6 + index / 10,
    "source.retrieved",
    { evidence_id },
  ]),
  started(5.4, "verification"),
  succeeded(5.9, "retrieval", 2),
  ...fixtureDraft.requirements.map(({ requirement_id, status, evidence_ids }, index): Step => [
    6 + index / 10,
    "requirement.status_changed",
    { requirement_id, status, evidence_ids },
  ]),
  succeeded(6.8, "verification"),
  [6.8, "task.skipped", { task_id: "correction", reason_code: "not_needed" }],
  [7, "draft.revision_created", { draft_revision: fixtureDraft.draft_revision }],
  succeeded(7.1, "run"),
  [7.1, "run.status_changed", { status: "AWAITING_REVIEW" }],
];

/** As the server would send them. parseRunEvent checks each one in the tests. */
export const recordedEvents: unknown[] = steps.map(([seconds, type, payload], index) => ({
  schema_version: "1.0",
  run_id: RUN_ID,
  event_id: `evt_syn_fixture_${String(index + 1).padStart(3, "0")}`,
  sequence: index + 1,
  occurred_at: new Date(
    Date.parse(recordedStart.observed_at) + Math.round(seconds * 1000),
  ).toISOString(),
  type,
  payload,
}));

/** The same run for the replay, which has no server to read it from. */
export const recording: Recording = {
  start: recordedStart,
  events: recordedEvents.map((raw) => {
    const event = parseRunEvent(raw);
    if (!event) throw new Error("The recorded run has an event that cannot be read");
    return event;
  }),
};
