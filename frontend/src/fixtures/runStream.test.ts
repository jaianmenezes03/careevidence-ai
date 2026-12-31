// @vitest-environment node
import { expect, it } from "vitest";

import { addEvent, createCaseRuns } from "./caseRuns";
import { streamEvents, writeEvent } from "./runStream";

it("sends the events after the last one, then each new one, and closes at the end", async () => {
  const [entry] = createCaseRuns();
  if (!entry) throw new Error("Expected a run");
  const total = entry.events.length;
  let ended = false;
  const headers = { "Last-Event-ID": String(total - 1) };
  const request = new Request("http://api.test", { headers });
  const response = streamEvents(entry, request, () => ended);
  const text = response.text();
  ended = true;
  addEvent(entry, "2026-01-19T10:30:00Z", {
    type: "run.status_changed",
    payload: { status: "CANCELLED" },
  });
  expect(await text).toBe(
    `retry: 1000\n\n${writeEvent(entry.events[total - 1])}${writeEvent(entry.events[total])}`,
  );
  expect(entry.listeners.size).toBe(0);
});
