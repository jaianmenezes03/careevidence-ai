import { createParser } from "eventsource-parser";

import { ApiError, errorFromResponse } from "../errors";

// The events of a run as they happen (GAP-40). Read with fetch and not with EventSource, which
// hides the HTTP status: a 401 would look like a lost connection and be tried forever.

/** The server sends a comment every 15 seconds. Three of them missing means a dead connection. */
export const SILENCE_MS = 45_000;
/** Far more than any event, which has only IDs, statuses and codes. */
const MAX_EVENT_LENGTH = 256 * 1024;

export interface StreamHandlers {
  onOpen: () => void;
  /** One event for parseRunEvent, or undefined when its text is not JSON. */
  onEvent: (raw: unknown) => void;
  /** How long the server asks to wait before the next connection. */
  onRetry: (milliseconds: number) => void;
}

/**
 * One connection. It resolves when the server closes it and fails with an ApiError. An abort
 * passes through untouched.
 */
export async function streamRunEvents(
  baseUrl: string,
  runId: string,
  after: number,
  handlers: StreamHandlers,
  signal: AbortSignal,
): Promise<void> {
  const silence = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  const heard = () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      silence.abort();
    }, SILENCE_MS);
  };
  const orNetworkError = (cause: unknown): never => {
    if (signal.aborted) throw cause;
    throw new ApiError("network", undefined, undefined, { cause });
  };

  heard();
  try {
    const response = await fetch(`${baseUrl}/v1/runs/${encodeURIComponent(runId)}/events`, {
      headers: { Accept: "text/event-stream", "Last-Event-ID": String(after) },
      cache: "no-store",
      signal: AbortSignal.any([signal, silence.signal]),
    }).catch(orNetworkError);
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => undefined);
      throw errorFromResponse(response, body);
    }
    const type = response.headers.get("Content-Type") ?? "";
    if (!response.body || !type.startsWith("text/event-stream")) {
      await response.body?.cancel();
      throw new ApiError("contract", response.status);
    }
    handlers.onOpen();

    let tooLong = false as boolean;
    const parser = createParser({
      maxBufferSize: MAX_EVENT_LENGTH,
      onEvent: ({ data }) => {
        handlers.onEvent(readJson(data));
      },
      onRetry: handlers.onRetry,
      // Other parse errors are fields that the SSE standard says to ignore.
      onError: ({ type: problem }) => {
        if (problem === "max-buffer-size-exceeded") tooLong = true;
      },
    });
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    for (;;) {
      const { done, value } = await reader.read().catch(orNetworkError);
      // An event cut by the end of the connection is dropped. The next connection sends it again.
      if (done) return;
      heard();
      parser.feed(decoder.decode(value, { stream: true }));
      if (tooLong) {
        await reader.cancel();
        throw new ApiError("contract", response.status);
      }
    }
  } finally {
    clearTimeout(timer);
  }
}

function readJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}
