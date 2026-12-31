import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { RunsApi } from "../../api/proposed/runs";
import { openApp } from "../../app/testing";
import { recording } from "../../fixtures/runEvents";

const total = recording.events.length;
const request = vi.fn(() => Promise.reject(new Error("No request is allowed")));
const runs: RunsApi = { get: request, getEvents: request, cancel: request, stream: request };

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("fetch", request);
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});
afterEach(() => {
  // Nothing on this screen talks to a server, whatever the test did.
  expect(request).not.toHaveBeenCalled();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const open = (path = "/ai-lab/replay") => openApp(path, { recording, runs, fixture: true });
const button = (name: string) => screen.getByRole("button", { name });
const press = (name: string) => fireEvent.click(button(name));
/** In small parts, because each event sets the timer of the next one only after a render. */
async function wait(milliseconds: number) {
  for (let left = milliseconds; left > 0; left -= 50) {
    await act(() => vi.advanceTimersByTimeAsync(Math.min(left, 50)));
  }
}
const expectPosition = (position: number) => {
  expect(screen.getByText(`Event ${String(position)} of ${String(total)}`)).toBeInTheDocument();
};

it("says that it is a recording and waits for the person", async () => {
  open();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Recorded run");
  expect(screen.getByText("Recorded simulation")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Cancel run" })).not.toBeInTheDocument();
  await wait(10_000);
  expectPosition(0);
  expect(screen.getByRole("status")).toHaveTextContent("Queued");
  expect(button("Reset")).toHaveAttribute("aria-disabled", "true");
});

it("plays at the recorded pace, pauses and goes on to the end", async () => {
  open();
  press("Play");
  await wait(99);
  expectPosition(0);
  await wait(2_000);
  press("Pause");
  const paused = screen.getByText(/^Event \d+ of/).textContent;
  expect(paused).not.toBe(`Event 0 of ${String(total)}`);
  await wait(10_000);
  expect(screen.getByText(/^Event \d+ of/)).toHaveTextContent(paused);
  expect(screen.getByRole("status")).toHaveTextContent("Running");

  press("Play");
  expect(screen.getByText(/^Event \d+ of/).parentElement).toHaveAttribute("aria-live", "off");
  await wait(10_000);
  expectPosition(total);
  expect(screen.getByRole("status")).toHaveTextContent("Awaiting review");
  expect(button("Play")).toHaveAttribute("aria-disabled", "true");
  expect(button("Step")).toHaveAttribute("aria-disabled", "true");
  press("Play");
  press("Step");
  expectPosition(total);
});

it("moves one event at a time and announces it", async () => {
  open();
  press("Step");
  press("Step");
  expectPosition(2);
  const live = screen.getByText(/^Event 2 of/).parentElement;
  expect(live).toHaveAttribute("aria-live", "polite");
  expect(live).toHaveTextContent("Task run queued");
  expect(
    within(screen.getByRole("list", { name: "Events" })).getAllByRole("listitem"),
  ).toHaveLength(2);

  press("Play");
  press("Step");
  expectPosition(3);
  await wait(10_000);
  expectPosition(3);
});

it("goes back to the start and stops there", async () => {
  open();
  press("Play");
  await wait(3_000);
  press("Reset");
  expectPosition(0);
  expect(screen.getByText("Before the first event")).toBeInTheDocument();
  expect(screen.queryByRole("list", { name: "Tasks" })).not.toBeInTheDocument();
  await wait(10_000);
  expectPosition(0);
  press("Play");
  await wait(10_000);
  expectPosition(total);
});

it("stops its timer when the person leaves", async () => {
  const router = open();
  const started = vi.spyOn(globalThis, "setTimeout");
  const stopped = vi.spyOn(globalThis, "clearTimeout");
  press("Play");
  const index = started.mock.calls.findIndex(([, delay]) => delay === 100);
  const timer: unknown = started.mock.results[index]?.value;
  expect(timer).toBeDefined();
  expect(stopped).not.toHaveBeenCalledWith(timer);
  await act(() => router.navigate("/nothing-here"));
  expect(stopped).toHaveBeenCalledWith(timer);
});

it("is offered where no run is selected, only if there is a recording", () => {
  open("/ai-lab/runs");
  expect(screen.getByRole("link", { name: "Open the recorded simulation" })).toHaveAttribute(
    "href",
    "/ai-lab/replay",
  );
});

it("is not offered without a recording", () => {
  openApp("/ai-lab/runs");
  expect(screen.queryByRole("link", { name: /recorded/ })).not.toBeInTheDocument();
});
