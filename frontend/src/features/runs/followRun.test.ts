// @vitest-environment node
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ApiError } from "../../api/errors";
import type { StreamHandlers } from "../../api/proposed/runStream";
import { type Connection, followRun, waitAfter } from "./followRun";

type Connect = (after: number, handlers: StreamHandlers, signal: AbortSignal) => Promise<void>;

beforeEach(() => {
  vi.useFakeTimers();
  // The longest wait of the range.
  vi.spyOn(Math, "random").mockReturnValue(1);
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const untilAborted = (signal: AbortSignal) =>
  new Promise<never>((_, reject) => {
    signal.addEventListener("abort", () => {
      reject(new Error("aborted"));
    });
  });

/** Each connection does the next step, and the last step repeats. */
function follow(...steps: Connect[]) {
  let sequence = 0;
  const leaving = new AbortController();
  const states: Connection[] = [];
  let calls = 0;
  const connect = vi.fn<Connect>((...input) => {
    calls += 1;
    const step = steps[Math.min(calls, steps.length) - 1];
    if (!step) throw new Error("No step");
    return step(...input);
  });
  const recover = vi.fn(() => {
    sequence = 100;
    return Promise.resolve();
  });
  const ended = followRun({
    connect,
    recover,
    lastSequence: () => sequence,
    receive: (raw) => {
      if (raw === "bad") return false;
      sequence = raw as number;
      return true;
    },
    onConnection: (state) => states.push(state),
    signal: leaving.signal,
  });
  return { connect, recover, states, leaving, ended };
}
const fail = (kind: ApiError["kind"]) => () => Promise.reject(new ApiError(kind));

it("resumes after the last event when the connection is cut", async () => {
  const { connect, states } = follow(
    (_, handlers) => {
      handlers.onOpen();
      handlers.onEvent(1);
      handlers.onEvent(2);
      return Promise.reject(new ApiError("network"));
    },
    (_after, handlers, signal) => {
      handlers.onOpen();
      return untilAborted(signal);
    },
  );
  await vi.advanceTimersByTimeAsync(1_000);
  expect(connect.mock.calls.map(([after]) => after)).toEqual([0, 2]);
  expect(states).toEqual(["live", "lost", "live"]);
});

it("waits longer after each failure, up to a limit, and starts over after progress", async () => {
  const { connect } = follow(
    ...Array.from({ length: 7 }, () => fail("unavailable")),
    (_, handlers) => {
      handlers.onEvent(1);
      return Promise.resolve();
    },
    (_after, _handlers, signal) => untilAborted(signal),
  );
  await vi.advanceTimersByTimeAsync(0);
  let calls = 1;
  for (const wait of [1_000, 2_000, 4_000, 8_000, 16_000, 30_000, 30_000, 1_000]) {
    await vi.advanceTimersByTimeAsync(wait - 1);
    expect(connect).toHaveBeenCalledTimes(calls);
    await vi.advanceTimersByTimeAsync(1);
    calls += 1;
    expect(connect).toHaveBeenCalledTimes(calls);
  }
});

it("spreads the waits and follows the time that the server asks for", async () => {
  expect(waitAfter(0, 1_000, 0)).toBe(500);
  expect(waitAfter(20, 1_000, 1)).toBe(30_000);
  const { connect } = follow((_, handlers) => {
    handlers.onRetry(5_000);
    return Promise.resolve();
  });
  await vi.advanceTimersByTimeAsync(4_999);
  expect(connect).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(1);
  expect(connect).toHaveBeenCalledTimes(2);
});

it.each(["unauthorized", "not-found", "contract", "unexpected"] as const)(
  "stops for good after %s and reads the state once",
  async (kind) => {
    const { connect, recover, states, ended } = follow(fail(kind));
    await ended;
    await vi.advanceTimersByTimeAsync(120_000);
    expect(connect).toHaveBeenCalledTimes(1);
    expect(recover).toHaveBeenCalledTimes(1);
    expect(states).toEqual(["off"]);
  },
);

it("reads the state after an event it cannot apply, and resumes from there", async () => {
  const signals: AbortSignal[] = [];
  const { connect, recover } = follow(
    (_, handlers, signal) => {
      signals.push(signal);
      const closed = untilAborted(signal);
      handlers.onEvent(1);
      handlers.onEvent("bad");
      // The rest of the same chunk is ignored.
      handlers.onEvent(7);
      return closed;
    },
    (_after, _handlers, signal) => untilAborted(signal),
  );
  await vi.advanceTimersByTimeAsync(1_000);
  expect(signals[0]?.aborted).toBe(true);
  expect(recover).toHaveBeenCalledTimes(1);
  expect(connect.mock.calls.map(([after]) => after)).toEqual([0, 100]);
});

it.each([
  ["connected", (_: number, __: StreamHandlers, signal: AbortSignal) => untilAborted(signal)],
  ["waiting to try again", fail("network")],
])("ends at once when the person leaves while %s", async (_, step) => {
  const { connect, leaving, ended } = follow(step);
  await vi.advanceTimersByTimeAsync(0);
  leaving.abort();
  await ended;
  await vi.advanceTimersByTimeAsync(60_000);
  expect(connect).toHaveBeenCalledTimes(1);
  expect(vi.getTimerCount()).toBe(0);
});
