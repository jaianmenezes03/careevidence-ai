import { HttpResponse } from "msw";

import type { RunEntry } from "./caseRuns";

const HEARTBEAT_MS = 15_000;

/** One event as the server would write it. The number is the ID, so a client can resume. */
export const writeEvent = (event: unknown) => {
  const { sequence } = event as { sequence: number };
  return `id: ${String(sequence)}\ndata: ${JSON.stringify(event)}\n\n`;
};

/** The rules proposed for the live events: those after Last-Event-ID, then each new one. */
export function streamEvents(entry: RunEntry, request: Request, hasRunEnded: () => boolean) {
  const encoder = new TextEncoder();
  let sent = Number(request.headers.get("Last-Event-ID") ?? 0);
  let stop: () => void = () => undefined;
  const body = new ReadableStream<Uint8Array>({
    start: (controller) => {
      const write = (text: string) => {
        controller.enqueue(encoder.encode(text));
      };
      const sendNew = () => {
        for (const event of entry.events.slice(sent)) write(writeEvent(event));
        sent = entry.events.length;
        if (!hasRunEnded()) return;
        stop();
        controller.close();
      };
      const heartbeat = setInterval(() => {
        write(": still here\n\n");
      }, HEARTBEAT_MS);
      stop = () => {
        clearInterval(heartbeat);
        entry.listeners.delete(sendNew);
      };
      request.signal.addEventListener("abort", () => {
        stop();
      });
      entry.listeners.add(sendNew);
      write("retry: 1000\n\n");
      sendNew();
    },
    cancel: () => {
      stop();
    },
  });
  return new HttpResponse(body, { headers: { "Content-Type": "text/event-stream" } });
}
