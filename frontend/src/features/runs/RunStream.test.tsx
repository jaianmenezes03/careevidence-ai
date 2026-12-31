import { act, screen, within } from "@testing-library/react";
import { http } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";

import { ApiError } from "../../api/errors";
import { createRunsApi, type RunsApi } from "../../api/proposed/runs";
import type { StreamHandlers } from "../../api/proposed/runStream";
import { openApp } from "../../app/testing";
import { fixtureDraft } from "../../fixtures/drafts";
import { problem } from "../../fixtures/handlers";
import { recordedEvents } from "../../fixtures/runEvents";
import { createRunFixtures, RUNNING_RUN_ID } from "../../fixtures/runs";

interface Opened extends StreamHandlers {
  after: number;
  signal: AbortSignal;
  fail: (error: ApiError) => void;
}

const server = setupServer();
let opened: Opened[];
let runs: RunsApi;
const FIRST = 15;

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
});
beforeEach(() => {
  opened = [];
  // The network is tested in runStream.test.ts. Here the test is the server.
  runs = {
    ...createRunsApi("http://api.test"),
    stream: (_, after, handlers, signal) =>
      new Promise((_resolve, reject) => {
        signal.addEventListener("abort", () => {
          reject(new Error("aborted"));
        });
        opened.push({ ...handlers, after, signal, fail: reject });
      }),
  };
  server.resetHandlers(...createRunFixtures().handlers);
  // jsdom has no scrolling.
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
  // The shortest wait.
  vi.spyOn(Math, "random").mockReturnValue(0);
});
afterEach(() => {
  vi.restoreAllMocks();
});
afterAll(() => {
  server.close();
});

const open = (runId = RUNNING_RUN_ID) => openApp(`/ai-lab/runs/${runId}`, { runs, fixture: true });
const connection = (index = 0) =>
  vi.waitFor(
    () => {
      const found = opened[index];
      if (!found) throw new Error("Not connected yet");
      return found;
    },
    { timeout: 3_000 },
  );
/** The next events of the recording, as events of the running run. */
const later = (index: number) => ({
  ...(recordedEvents[index] as object),
  run_id: RUNNING_RUN_ID,
});
const eventCount = () =>
  within(screen.getByRole("list", { name: "Events" })).getAllByRole("listitem").length;

it("shows events as they happen, once each, and closes after the end", async () => {
  open();
  const stream = await connection();
  expect(stream.after).toBe(FIRST);
  act(() => {
    stream.onOpen();
  });
  expect(screen.getByText("Updates appear here as they happen.")).toBeInTheDocument();
  act(() => {
    stream.onEvent(later(FIRST));
    stream.onEvent(later(FIRST));
    stream.onEvent(later(FIRST + 1));
  });
  await vi.waitFor(() => {
    expect(eventCount()).toBe(FIRST + 2);
  });
  expect(opened).toHaveLength(1);

  act(() => {
    stream.onEvent({
      ...later(FIRST + 2),
      type: "run.status_changed",
      payload: { status: "CANCELLED" },
    });
  });
  await vi.waitFor(() => {
    expect(screen.getByRole("status")).toHaveTextContent("Cancelled");
  });
  expect(stream.signal.aborted).toBe(true);
});

it("goes back to polling when the connection is lost, and resumes after the last event", async () => {
  open();
  const stream = await connection();
  act(() => {
    stream.onOpen();
    stream.onEvent(later(FIRST));
  });
  await act(async () => {
    stream.fail(new ApiError("network"));
    await Promise.resolve();
  });
  expect(await screen.findByText(/Live updates stopped/)).toHaveTextContent("every 5 seconds");
  expect((await connection(1)).after).toBe(FIRST + 1);
});

it.each([
  ["a hole in the sequence", () => later(FIRST + 1)],
  ["an event of another version", () => ({ ...later(FIRST), schema_version: "2.0" })],
  ["a text that is not JSON", () => undefined],
])("reads the state again after %s", async (_, event) => {
  const get = vi.spyOn(runs, "get");
  open();
  const stream = await connection();
  const before = get.mock.calls.length;
  act(() => {
    stream.onOpen();
    stream.onEvent(event());
  });
  expect(stream.signal.aborted).toBe(true);
  const next = await connection(1);
  expect(get.mock.calls.length).toBe(before + 1);
  expect(next.after).toBeGreaterThanOrEqual(FIRST);
});

it("removes the run when the stream answers that access has ended", async () => {
  open();
  const stream = await connection();
  server.use(http.get("*/v1/runs/:id", () => problem(401, "Title", "Internal")));
  stream.fail(new ApiError("unauthorized", 401));
  expect(await screen.findByRole("alert")).toHaveTextContent("No access");
  // A late event does not bring the run back.
  act(() => {
    stream.onEvent(later(FIRST));
  });
  expect(screen.queryByRole("list", { name: "Events" })).not.toBeInTheDocument();
  expect(opened).toHaveLength(1);
});

it("keeps polling when the server has no stream", async () => {
  open();
  const stream = await connection();
  stream.fail(new ApiError("contract", 200));
  await act(async () => {
    await Promise.resolve();
  });
  expect(await screen.findByText("The page checks for updates every 5 seconds.")).toBeVisible();
  expect(eventCount()).toBe(FIRST);
});

it("opens no connection while a person reviews, and closes it when they leave", async () => {
  const app = open(fixtureDraft.run_id);
  await screen.findByText(/every 30 seconds/);
  expect(opened).toHaveLength(0);
  await act(() => app.navigate(`/ai-lab/runs/${RUNNING_RUN_ID}`));
  const stream = await connection();
  await act(() => app.navigate("/cases"));
  expect(stream.signal.aborted).toBe(true);
});
