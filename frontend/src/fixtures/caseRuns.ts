import type { KnownRunEvent, RunSnapshot } from "../api/proposed/runEvents";
import { recordedEvents, recordedStart } from "./runEvents";

// The runs of the other cases of the inbox, so every link opens its own run. Hand-written and
// illustrative: they repeat steps of the recorded run, without its sources and requirements.

export interface RunEntry {
  start: RunSnapshot;
  events: unknown[];
  /** Open connections, told about each new event. */
  listeners: Set<() => void>;
}

type Change = Pick<KnownRunEvent, "type" | "payload">;

/** Adds one event at the end, with the next number. */
export function addEvent(entry: RunEntry, occurredAt: string, change: Change) {
  const sequence = entry.events.length + 1;
  entry.events.push({
    schema_version: "1.0",
    run_id: entry.start.run_id,
    event_id: `evt_syn_fixture_added_${String(sequence)}`,
    sequence,
    occurred_at: occurredAt,
    ...change,
  });
  for (const tell of entry.listeners) tell();
}

/** Seconds after a time, as the server writes it. */
export const after = (time: string, seconds: number) =>
  new Date(Date.parse(time) + seconds * 1000).toISOString();

const recorded = recordedEvents as KnownRunEvent[];

function createRun(number: string, startedAt: string, steps: KnownRunEvent[]): RunEntry {
  const entry: RunEntry = {
    start: {
      ...recordedStart,
      run_id: `run_syn_fixture_case_${number}`,
      case_id: `case_syn_fixture_${number}`,
      observed_at: startedAt,
    },
    events: [],
    listeners: new Set(),
  };
  for (const { occurred_at, type, payload } of steps) {
    const seconds = (Date.parse(occurred_at) - Date.parse(recordedStart.observed_at)) / 1000;
    addEvent(entry, after(startedAt, seconds), { type, payload });
  }
  return entry;
}

const withDraft = recorded
  .filter(({ type }) => type !== "source.retrieved" && type !== "requirement.status_changed")
  .map((event) =>
    event.type === "draft.revision_created" ? { ...event, payload: { draft_revision: 1 } } : event,
  );

/** Stopped during its second attempt to retrieve. */
const RUNNING_EVENTS = 15;
/** The status and the first task only. */
const FAILED_EVENTS = 3;

export function createCaseRuns(): RunEntry[] {
  const finalized = createRun("05", "2026-01-17T13:10:00.000Z", withDraft);
  addEvent(finalized, "2026-01-17T13:20:00.000Z", {
    type: "run.status_changed",
    payload: { status: "FINALIZED" },
  });
  const failed = createRun("06", "2026-01-18T09:57:58.000Z", recorded.slice(0, FAILED_EVENTS));
  addEvent(failed, "2026-01-18T09:58:00.000Z", {
    type: "task.finished",
    payload: {
      task_id: "run",
      attempt: 1,
      outcome: "FAILED",
      reason_code: "dependency_unavailable",
    },
  });
  addEvent(failed, "2026-01-18T09:58:00.000Z", {
    type: "run.status_changed",
    payload: { status: "FAILED" },
  });
  return [
    createRun("03", recordedStart.observed_at, recorded.slice(0, RUNNING_EVENTS)),
    createRun("04", "2026-01-18T16:36:52.000Z", withDraft),
    finalized,
    failed,
    createRun("07", "2026-01-19T11:12:00.000Z", []),
    createRun("08", "2026-01-16T17:05:52.000Z", withDraft),
  ];
}
