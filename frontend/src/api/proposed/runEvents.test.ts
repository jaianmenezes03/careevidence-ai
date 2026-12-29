// @vitest-environment node
import { expect, it } from "vitest";

import { recordedEvents, recordedStart } from "../../fixtures/runEvents";
import { parseRunEvent, runSnapshotSchema } from "./runEvents";

const envelope = {
  schema_version: "1.0",
  run_id: "run_1",
  event_id: "evt_1",
  sequence: 1,
  occurred_at: "2026-01-19T10:20:00Z",
};
const finished = {
  ...envelope,
  type: "task.finished",
  payload: { task_id: "context", attempt: 1, outcome: "SUCCEEDED", reason_code: null },
};

it("reads every event of the recorded run", () => {
  expect(runSnapshotSchema.parse(recordedStart)).toEqual(recordedStart);
  expect(recordedEvents.map(parseRunEvent)).toEqual(recordedEvents);
});

it("keeps the place of an event added in a later 1.x version, without its content", () => {
  const event = { ...envelope, schema_version: "1.7", type: "usage.recorded", payload: { a: 1 } };
  expect(parseRunEvent(event)).toEqual({ ...envelope, schema_version: "1.7", type: "unknown" });
});

it("drops fields that are not in the contract", () => {
  const payload = { ...finished.payload, prompt: "never shown" };
  expect(parseRunEvent({ ...finished, payload })).toEqual(finished);
});

it.each([
  ["another major version", { ...finished, schema_version: "2.0" }],
  ["no version", { ...finished, schema_version: undefined }],
  ["a known type with a wrong payload", { ...finished, payload: { task_id: "context" } }],
  ["a sequence that is not a number", { ...finished, sequence: "1" }],
  ["a time without a zone", { ...finished, occurred_at: "2026-01-19T10:20:00" }],
  ["something that is not an event", "ping"],
])("refuses %s", (_, event) => {
  expect(parseRunEvent(event)).toBeNull();
});
