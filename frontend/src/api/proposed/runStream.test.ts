// @vitest-environment node
import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import type { AddressInfo } from "node:net";

import { afterEach, expect, it, vi } from "vitest";

import { SILENCE_MS, streamRunEvents } from "./runStream";

// A real server, because a mock cannot cut a connection in the middle of an event.
type Answer = (response: ServerResponse, request: IncomingMessage) => void;

const closers: (() => void)[] = [];
afterEach(() => {
  vi.useRealTimers();
  for (const close of closers.splice(0)) close();
});

async function serve(answer: Answer): Promise<string> {
  const server = createServer((request, response) => {
    answer(response, request);
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  closers.push(() => {
    server.closeAllConnections();
    server.close();
  });
  return `http://127.0.0.1:${String((server.address() as AddressInfo).port)}`;
}

function connect(url: string, after = 0, leaving = new AbortController()) {
  const handlers = { onOpen: vi.fn(), onEvent: vi.fn(), onRetry: vi.fn() };
  const ended = streamRunEvents(url, "run/1", after, handlers, leaving.signal);
  // Each test looks at the result later.
  ended.catch(() => undefined);
  return { ...handlers, ended, leaving };
}
const sse = { "Content-Type": "text/event-stream; charset=utf-8" };

it("asks for the events after the last one and reads them in pieces", async () => {
  const requests: IncomingMessage[] = [];
  const url = await serve((response, request) => {
    requests.push(request);
    response.writeHead(200, sse);
    const bytes = Buffer.from(': hi\nretry: 2500\n\nid: 13\ndata: {"a":"é"}\n\ndata: {"a":2}\n\n');
    // The cut falls inside the two bytes of "é".
    const cut = bytes.indexOf(0xc3) + 1;
    response.write(bytes.subarray(0, cut));
    setTimeout(() => response.end(bytes.subarray(cut)), 20);
  });
  const { ended, onOpen, onEvent, onRetry } = connect(url, 12);
  await ended;
  expect(requests[0]?.url).toBe("/v1/runs/run%2F1/events");
  expect(requests[0]?.headers).toMatchObject({
    accept: "text/event-stream",
    "last-event-id": "12",
  });
  expect(onOpen).toHaveBeenCalledOnce();
  expect(onRetry).toHaveBeenCalledWith(2500);
  expect(onEvent.mock.calls).toEqual([[{ a: "é" }], [{ a: 2 }]]);
});

it("drops an event that was cut in the middle", async () => {
  const url = await serve((response) => {
    response.writeHead(200, sse);
    response.write('data: {"a":1}\n\ndata: {"a":');
    setTimeout(() => response.destroy(), 20);
  });
  const { ended, onEvent } = connect(url);
  await expect(ended).rejects.toMatchObject({ kind: "network", canRetry: true });
  expect(onEvent.mock.calls).toEqual([[{ a: 1 }]]);
});

it("gives an event that is not JSON as undefined", async () => {
  const url = await serve((response) => {
    response.writeHead(200, sse).end("data: {oops\n\n");
  });
  const { ended, onEvent } = connect(url);
  await ended;
  expect(onEvent.mock.calls).toEqual([[undefined]]);
});

it.each([
  [401, "unauthorized", false],
  [404, "not-found", false],
  [500, "unexpected", false],
  [503, "unavailable", true],
])("fails with the status %i, unlike EventSource", async (status, kind, canRetry) => {
  const url = await serve((response) => {
    response.writeHead(status, { "Content-Type": "text/html" }).end("<p>Internal</p>");
  });
  const { ended, onOpen } = connect(url);
  await expect(ended).rejects.toMatchObject({ kind, canRetry, status });
  expect(onOpen).not.toHaveBeenCalled();
});

it.each([
  ["an answer that is not a stream", { "Content-Type": "application/json" }, "{}"],
  ["an event with no end", sse, `data: ${"a".repeat(300 * 1024)}`],
])("does not try again after %s", async (_, headers, body) => {
  const url = await serve((response) => {
    response.writeHead(200, headers).write(body);
  });
  await expect(connect(url).ended).rejects.toMatchObject({ kind: "contract", canRetry: false });
});

it("closes the connection when the person leaves", async () => {
  const closed = vi.fn();
  const url = await serve((response) => {
    response.on("close", closed);
    response.writeHead(200, sse).write('data: {"a":1}\n\n');
  });
  const { ended, onEvent, leaving } = connect(url);
  await vi.waitFor(() => {
    expect(onEvent).toHaveBeenCalled();
  });
  leaving.abort();
  await expect(ended).rejects.toMatchObject({ name: "AbortError" });
  await vi.waitFor(() => {
    expect(closed).toHaveBeenCalled();
  });
});

it("gives up on a connection that went silent, and a comment keeps it", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  let write: (text: string) => void = () => undefined;
  const url = await serve((response) => {
    response.writeHead(200, sse);
    write = (text) => response.write(text);
    write("data: 1\n\n");
  });
  const { ended, onEvent } = connect(url);
  const seen = (count: number) =>
    vi.waitFor(() => {
      expect(onEvent).toHaveBeenCalledTimes(count);
    });
  // waitFor also moves the fake clock, by less than this difference.
  const almost = SILENCE_MS - 5_000;
  await seen(1);
  vi.advanceTimersByTime(almost);
  write(": still here\n\ndata: 2\n\n");
  await seen(2);
  vi.advanceTimersByTime(almost);
  write("data: 3\n\n");
  await seen(3);
  vi.advanceTimersByTime(SILENCE_MS);
  await expect(ended).rejects.toMatchObject({ kind: "network" });
});
