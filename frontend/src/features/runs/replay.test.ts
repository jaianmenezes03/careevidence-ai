import { expect, it } from "vitest";

import { recording } from "../../fixtures/runEvents";
import { delayToNext, stateAt } from "./replay";
import { createRunState, receiveEvent } from "./runState";

const total = recording.events.length;

it("gives the state of a live run at every position", () => {
  let live = createRunState(recording.start);
  expect(stateAt(recording, 0)).toEqual(live);
  recording.events.forEach((event, index) => {
    live = receiveEvent(live, event);
    expect(stateAt(recording, index + 1)).toEqual(live);
    expect(live.run.last_sequence).toBe(index + 1);
  });
  expect(live).toMatchObject({ needsSnapshot: null, pending: [], hasAllEvents: true });
  expect(live.run.status).toBe("AWAITING_REVIEW");
});

it("waits as long as the recorded run did", () => {
  expect(delayToNext(recording, 0)).toBe(100);
  // Queued at the same time.
  expect(delayToNext(recording, 1)).toBe(0);
  expect(delayToNext(recording, total)).toBe(0);
  const delays = recording.events.map((_, position) => delayToNext(recording, position));
  expect(delays.reduce((sum, delay) => sum + delay)).toBe(7_100);
});

it("does not wait for an event with an earlier time", () => {
  const [first, second] = recording.events;
  if (!first || !second) throw new Error("Missing events");
  const early = { ...second, occurred_at: "2026-01-01T00:00:00.000Z" };
  expect(delayToNext({ ...recording, events: [first, early] }, 1)).toBe(0);
});
