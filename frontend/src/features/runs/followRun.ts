import { ApiError } from "../../api/errors";
import type { StreamHandlers } from "../../api/proposed/runStream";

const FIRST_WAIT_MS = 1_000;
const MAX_WAIT_MS = 30_000;

/**
 * - connecting: the first connection is not open yet
 * - live: events arrive as they happen
 * - lost: it was cut or refused for now, and another attempt will come
 * - off: this server cannot send them, so only polling is left
 */
export type Connection = "connecting" | "live" | "lost" | "off";

interface FollowOptions {
  connect: (after: number, handlers: StreamHandlers, signal: AbortSignal) => Promise<void>;
  /** The last event applied, whoever brought it. */
  lastSequence: () => number;
  /** Takes one event. False when the events alone can no longer give the state. */
  receive: (raw: unknown) => boolean;
  /** Reads the state from the server. Never fails. */
  recover: () => Promise<void>;
  onConnection: (connection: Connection) => void;
  signal: AbortSignal;
}

/** Waits longer after each failure in a row, and never the same for every browser. */
export const waitAfter = (failures: number, firstWait: number, random = Math.random()) =>
  Math.min(MAX_WAIT_MS, firstWait * 2 ** failures) * (0.5 + random / 2);

/** Keeps one connection at a time until the signal aborts or trying again cannot help. */
export async function followRun(options: FollowOptions): Promise<void> {
  const { connect, lastSequence, receive, recover, onConnection, signal } = options;
  let failures = 0;
  let firstWait = FIRST_WAIT_MS;
  while (!isAborted(signal)) {
    const before = lastSequence();
    const connection = new AbortController();
    let isBroken = false as boolean;
    try {
      await connect(
        before,
        {
          onOpen: () => {
            onConnection("live");
          },
          onRetry: (milliseconds) => {
            firstWait = Math.min(MAX_WAIT_MS, Math.max(FIRST_WAIT_MS, milliseconds));
          },
          onEvent: (raw) => {
            // The rest of a chunk still arrives after an abort.
            if (signal.aborted || isBroken || receive(raw)) return;
            isBroken = true;
            connection.abort();
          },
        },
        AbortSignal.any([signal, connection.signal]),
      );
    } catch (error) {
      if (isAborted(signal)) return;
      if (!isBroken && !(error instanceof ApiError && error.canRetry)) {
        onConnection("off");
        // Access may have ended, and the state of the run says so.
        await recover();
        return;
      }
    }
    if (isAborted(signal)) return;
    onConnection("lost");
    if (isBroken) await recover();
    // Only progress starts the waits over, so a server that always closes is not hurried.
    if (lastSequence() > before) failures = 0;
    await wait(waitAfter(failures, firstWait), signal);
    failures += 1;
  }
}

/** TypeScript does not know that the signal can change during an await. */
const isAborted = (signal: AbortSignal) => signal.aborted;

function wait(milliseconds: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    if (signal.aborted) {
      resolve();
      return;
    }
    const finish = () => {
      clearTimeout(timer);
      signal.removeEventListener("abort", finish);
      resolve();
    };
    const timer = setTimeout(finish, milliseconds);
    signal.addEventListener("abort", finish);
  });
}
