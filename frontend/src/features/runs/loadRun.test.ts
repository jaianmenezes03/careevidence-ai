// @vitest-environment node
import { expect, it, vi } from "vitest";

import { ApiError } from "../../api/errors";
import type { RunSnapshot } from "../../api/proposed/runEvents";
import { parseRunEvent } from "../../api/proposed/runEvents";
import type { RunsApi } from "../../api/proposed/runs";
import { recordedEvents, recordedStart } from "../../fixtures/runEvents";
import { addLaterEvents, loadRun } from "./loadRun";
import { nextCheck, pollingInterval } from "./runQueries";
import { createRunState, receiveEvent } from "./runState";

const RUN = recordedStart.run_id;
const snapshotAt = (count: number): RunSnapshot =>
  recordedEvents
    .slice(0, count)
    .map(parseRunEvent)
    .reduce(receiveEvent, createRunState(recordedStart)).run;

/** A server that has "count" events and answers with "events". */
function serve(count: number, events: unknown[] = recordedEvents.slice(0, count), pageSize = 10) {
  const isAfter = (after: number) => (event: unknown) =>
    (event as { sequence: number }).sequence > after;
  const api = {
    get: vi.fn<RunsApi["get"]>(() => Promise.resolve(snapshotAt(count))),
    getEvents: vi.fn<RunsApi["getEvents"]>((_, after) => {
      const rest = events.filter(isAfter(after));
      return Promise.resolve({ items: rest.slice(0, pageSize), has_more: rest.length > pageSize });
    }),
  };
  return api;
}
const replaceEvent = (index: number, event: unknown) => recordedEvents.with(index, event);

it("reads every page and has the whole history", async () => {
  const api = serve(recordedEvents.length);
  const state = await loadRun(api, RUN);
  expect(state.run).toEqual(snapshotAt(recordedEvents.length));
  expect(state.events).toEqual(recordedEvents);
  expect(state.hasAllEvents).toBe(true);
  expect(api.getEvents.mock.calls.map(([, after]) => after)).toEqual([0, 10, 20, 30]);
});

it("asks only for the new events in the next round, and for none when nothing changed", async () => {
  const first = await loadRun(serve(12), RUN);
  const idle = serve(12);
  expect(await loadRun(idle, RUN, first)).toEqual(first);
  expect(idle.getEvents).not.toHaveBeenCalled();

  const later = serve(15);
  const second = await loadRun(later, RUN, first);
  expect(later.getEvents.mock.calls.map(([, after]) => after)).toEqual([12]);
  expect(second.events).toHaveLength(15);
  expect(second.hasAllEvents).toBe(true);
});

it.each([
  [
    "an event it cannot read",
    replaceEvent(4, { ...(recordedEvents[4] as object), schema_version: "2.0" }),
  ],
  ["a lost event", recordedEvents.toSpliced(4, 1)],
  ["events that the server no longer has", recordedEvents.slice(25)],
])("settles %s with the state of the server, without asking in a loop", async (_, events) => {
  const api = serve(recordedEvents.length, events);
  const state = await loadRun(api, RUN);
  expect(state.run).toEqual(snapshotAt(recordedEvents.length));
  expect(state.needsSnapshot).toBeNull();
  expect(state.hasAllEvents).toBe(false);
  expect(api.get).toHaveBeenCalledTimes(1);
  // At most once more, after the events before the lost one.
  expect(api.getEvents.mock.calls.length).toBeLessThanOrEqual(2);

  const next = serve(recordedEvents.length, events);
  await loadRun(next, RUN, state);
  expect(next.getEvents).not.toHaveBeenCalled();
});

it("does not go back when a late answer has an older state", async () => {
  const current = await loadRun(serve(15), RUN);
  expect(await loadRun(serve(12), RUN, current)).toBe(current);
});

it("checks often while the run works, rarely while a person decides, and stops at the end", () => {
  expect(["QUEUED", "RUNNING"].map((s) => pollingInterval(s as "QUEUED"))).toEqual([5000, 5000]);
  expect(pollingInterval("AWAITING_REVIEW")).toBe(30_000);
  for (const status of ["FINALIZED", "REJECTED", "CANCELLED", "FAILED"] as const) {
    expect(pollingInterval(status)).toBe(false);
  }
});

it.each([
  ["network", 30_000],
  ["unavailable", 30_000],
  ["unauthorized", false],
  ["not-found", false],
  ["contract", false],
] as const)("after a failure of type %s, the next check is %s", async (kind, expected) => {
  const data = await loadRun(serve(12), RUN);
  expect(nextCheck(data, new ApiError(kind))).toBe(expected);
});

it("keeps the events that arrived while a slower answer was on its way", async () => {
  const loaded = await loadRun(serve(12), RUN);
  const live = recordedEvents.slice(12, 14).map(parseRunEvent).reduce(receiveEvent, loaded);
  const merged = addLaterEvents(await loadRun(serve(12), RUN, loaded), live);
  expect(merged).toEqual(live);
  expect(addLaterEvents(live, loaded)).toEqual(live);
  expect(addLaterEvents(loaded, undefined)).toEqual(loaded);
});

it("checks slowly while the events arrive live, and at the usual pace otherwise", async () => {
  const running = await loadRun(serve(12), RUN);
  expect(nextCheck(running, null, true)).toBe(30_000);
  expect(nextCheck(running, null, false)).toBe(5_000);
  const waiting = await loadRun(serve(recordedEvents.length), RUN);
  expect(nextCheck(waiting, null, true)).toBe(30_000);
});
