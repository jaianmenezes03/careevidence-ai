// @vitest-environment node
import { expect, it } from "vitest";

import {
  type KnownRunEvent,
  parseRunEvent,
  type RunEvent,
  type RunSnapshot,
} from "../../api/proposed/runEvents";
import { fixtureDraft } from "../../fixtures/drafts";
import { recordedEvents, recordedStart } from "../../fixtures/runEvents";
import {
  createRunState,
  MAX_PENDING,
  receiveEvent,
  receiveSnapshot,
  type RunState,
} from "./runState";

const recorded = recordedEvents.map(parseRunEvent);
const start = createRunState(recordedStart);
const receiveAll = (events: (RunEvent | null)[], from = start) => events.reduce(receiveEvent, from);
const inOrder = receiveAll(recorded);

type Change = KnownRunEvent extends infer Event
  ? Event extends KnownRunEvent
    ? Pick<Event, "type" | "payload">
    : never
  : never;

/** The event after "sequence - 1", one second later for each number. */
const event = (sequence: number, change: Change, id = `evt_${String(sequence)}`): RunEvent => ({
  schema_version: "1.0",
  run_id: recordedStart.run_id,
  event_id: id,
  sequence,
  occurred_at: new Date(Date.parse(recordedStart.observed_at) + sequence * 1000).toISOString(),
  ...change,
});
const status = (sequence: number, id?: string) =>
  event(sequence, { type: "run.status_changed", payload: { status: "RUNNING" } }, id);
const queued = event(1, {
  type: "task.queued",
  payload: { task_id: "context", parent_task_id: null, role: "context" },
});
const started = (sequence: number, attempt: number) =>
  event(sequence, { type: "task.started", payload: { task_id: "context", attempt } });
const finished = (sequence: number, attempt: number) =>
  event(sequence, {
    type: "task.finished",
    payload: { task_id: "context", attempt, outcome: "SUCCEEDED", reason_code: null },
  });
const taskOf = (state: RunState) => state.run.tasks[0];

/** A fixed order that looks random, so a failure can be repeated. */
function shuffle<T>(items: T[], seed: number): T[] {
  let value = seed;
  return items
    .map((item) => {
      value = (value * 48271) % 2147483647;
      return { item, value };
    })
    .sort((a, b) => a.value - b.value)
    .map(({ item }) => item);
}

it("ends the recorded run in the state of its draft", () => {
  expect(inOrder.needsSnapshot).toBeNull();
  expect(inOrder.pending).toEqual([]);
  expect(inOrder.events).toEqual(recorded);
  expect(inOrder.run).toMatchObject({
    status: fixtureDraft.status,
    draft_revision: fixtureDraft.draft_revision,
    last_sequence: recorded.length,
    observed_at: "2026-01-19T10:20:07.100Z",
  });
  const statuses = inOrder.run.tasks.map((task) => [task.task_id, task.status]);
  expect(Object.fromEntries(statuses)).toEqual({
    run: "SUCCEEDED",
    context: "SUCCEEDED",
    policy: "SUCCEEDED",
    retrieval: "SUCCEEDED",
    verification: "SUCCEEDED",
    correction: "SKIPPED",
  });
});

it("keeps both attempts of a retried task, with the times of the server", () => {
  const retrieval = inOrder.run.tasks.find((task) => task.task_id === "retrieval");
  expect(retrieval?.attempts).toEqual([
    {
      attempt: 1,
      started_at: "2026-01-19T10:20:02.600Z",
      ended_at: "2026-01-19T10:20:03.400Z",
      outcome: "FAILED",
      reason_code: "dependency_timeout",
    },
    {
      attempt: 2,
      started_at: "2026-01-19T10:20:04.400Z",
      ended_at: "2026-01-19T10:20:05.900Z",
      outcome: "SUCCEEDED",
      reason_code: null,
    },
  ]);
});

it("gives the same state for any order of arrival, with every event repeated", () => {
  for (let seed = 1; seed <= 50; seed++) {
    expect(receiveAll(shuffle([...recorded, ...recorded], seed)), `seed ${String(seed)}`).toEqual(
      inOrder,
    );
  }
});

it("does not change the state it received", () => {
  const before = structuredClone(inOrder);
  receiveEvent(inOrder, status(recorded.length + 1));
  expect(inOrder).toEqual(before);
});

it("stops at a gap and goes on when the missing event arrives", () => {
  const withGap = receiveAll([queued, finished(3, 1)]);
  expect(taskOf(withGap)?.status).toBe("QUEUED");
  expect(withGap.pending).toHaveLength(1);
  expect(withGap.run.last_sequence).toBe(1);

  const filled = receiveEvent(withGap, started(2, 1));
  expect(taskOf(filled)?.status).toBe("SUCCEEDED");
  expect(filled.pending).toEqual([]);
});

it("applies once an event that was sent again with a new number", () => {
  const state = receiveAll([queued, started(2, 1), { ...started(2, 1), sequence: 3 }]);
  expect(state.needsSnapshot).toBeNull();
  expect(state.events).toHaveLength(2);
  expect(state.run.last_sequence).toBe(3);
});

it("counts an unknown event in the sequence", () => {
  const unknown: RunEvent = { ...status(1), type: "unknown" };
  const state = receiveAll([unknown, status(2)]);
  expect(state.run).toMatchObject({ status: "RUNNING", last_sequence: 2 });
});

it("marks the attempt of a dead worker as interrupted, without an end time", () => {
  const state = receiveAll([queued, started(2, 1), started(3, 2)]);
  expect(taskOf(state)?.attempts).toMatchObject([
    { attempt: 1, outcome: "INTERRUPTED", ended_at: null },
    { attempt: 2, outcome: null, ended_at: null },
  ]);
});

it("keeps the request to cancel apart from the cancelled run", () => {
  const requested = receiveEvent(start, event(1, { type: "run.cancel_requested", payload: {} }));
  expect(requested.run).toMatchObject({ status: "QUEUED", cancel_requested: true });
  const cancelled = receiveEvent(
    requested,
    event(2, { type: "run.status_changed", payload: { status: "CANCELLED" } }),
  );
  expect(cancelled.run.status).toBe("CANCELLED");
});

it("compares times, not their text", () => {
  const noFraction = { ...status(1), occurred_at: "2026-01-19T10:20:05Z" };
  const later = { ...status(2), occurred_at: "2026-01-19T10:20:05.5Z" };
  const otherZone = { ...status(3), occurred_at: "2026-01-19T12:20:05+02:00" };
  expect(receiveAll([noFraction, later, otherZone]).run.observed_at).toBe(later.occurred_at);
});

it.each<[string, (RunEvent | null)[]]>([
  ["a task that was never queued", [started(1, 1)]],
  ["a task queued twice", [queued, { ...queued, sequence: 2, event_id: "evt_other" }]],
  ["the end of an attempt that never started", [queued, finished(2, 1)]],
  ["the late end of an older attempt", [queued, started(2, 1), started(3, 2), finished(4, 1)]],
  ["an attempt after the end of its task", [queued, started(2, 1), finished(3, 1), started(4, 2)]],
])("asks for a snapshot after %s", (_, events) => {
  const state = receiveAll(events);
  expect(state.needsSnapshot).toBe("inconsistent");
  // The event that does not fit is not counted as applied.
  expect(state.run.last_sequence).toBe(events.length - 1);
});

it.each<[string, RunEvent | null]>([
  ["an event it cannot read", null],
  ["an event of another run", { ...status(1), run_id: "run_other" }],
])("stops at %s until a snapshot arrives", (_, bad) => {
  const stopped = receiveEvent(start, bad);
  expect(stopped).toEqual({ ...start, needsSnapshot: "incompatible" });
  expect(receiveEvent(stopped, status(1))).toBe(stopped);
});

it("asks for a snapshot when too many events wait for a missing one", () => {
  const early = Array.from({ length: MAX_PENDING }, (_, index) => status(index + 2));
  const full = receiveAll(early);
  expect(full.needsSnapshot).toBeNull();
  expect(receiveEvent(full, status(MAX_PENDING + 2)).needsSnapshot).toBe("overflow");
});

it("starts from a snapshot in the middle of the run and says that events are missing", () => {
  const middle = receiveAll(recorded.slice(0, 12));
  const joined = receiveAll(recorded, createRunState(middle.run));
  expect(joined.run).toEqual(inOrder.run);
  expect(joined.events).toEqual(recorded.slice(12));
  expect(joined.hasAllEvents).toBe(false);
});

it("recovers from a gap with a snapshot and applies the events that waited", () => {
  const snapshot: RunSnapshot = receiveAll(recorded.slice(0, 20)).run;
  const withGap = receiveAll([...recorded.slice(0, 10), ...recorded.slice(18)]);
  const recovered = receiveSnapshot(withGap, snapshot);
  expect(recovered.run).toEqual(inOrder.run);
  expect(recovered.pending).toEqual([]);
  expect(recovered.hasAllEvents).toBe(false);
});

it("goes on after a snapshot that includes the event it could not read", () => {
  const stopped = receiveEvent(receiveAll(recorded.slice(0, 5)), null);
  const snapshot = receiveAll(recorded.slice(0, 6)).run;
  const state = receiveAll(recorded.slice(6), receiveSnapshot(stopped, snapshot));
  expect(state.run).toEqual(inOrder.run);
});

it("ignores a snapshot older than its own state, and refuses one of another run", () => {
  expect(receiveSnapshot(inOrder, recordedStart)).toBe(inOrder);
  expect(() => receiveSnapshot(inOrder, { ...recordedStart, run_id: "run_other" })).toThrow(
    "another run",
  );
});

it("keeps the list of events complete when the snapshot brings nothing new", () => {
  expect(receiveSnapshot(inOrder, inOrder.run)).toEqual(inOrder);
});
