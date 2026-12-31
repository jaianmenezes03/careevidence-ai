import createClient from "openapi-fetch";

import { unwrap } from "../cases";
import { ApiError } from "../errors";
import { z } from "../zod";
import { type RunSnapshot, runSnapshotSchema } from "./runEvents";
import { streamRunEvents, type StreamHandlers } from "./runStream";
import { runStatusSchema } from "./worklist";

// The state of a run (GAP-14), its events (GAP-40) and its cancellation (GAP-41). Only
// the fixture build creates this client. operations.test.ts fails when one of the endpoints
// becomes real.

const eventPageSchema = z.object({
  /** In order. Read one by one with parseRunEvent, so one bad event does not hide the others. */
  items: z.array(z.unknown()),
  /** The server has more events after these. */
  has_more: z.boolean(),
});

const cancelAcceptedSchema = z.object({
  run_id: z.string(),
  /** The status at that moment. The run is cancelled only when this says CANCELLED. */
  status: runStatusSchema,
  cancel_requested: z.literal(true),
});

export type RunEventPage = z.infer<typeof eventPageSchema>;
export type CancelAccepted = z.infer<typeof cancelAcceptedSchema>;

interface Answer<T> {
  200: { content: { "application/json": T } };
}

interface ProposedPaths {
  "/v1/runs/{run_id}": {
    get: { parameters: { path: { run_id: string } }; responses: Answer<RunSnapshot> };
  };
  "/v1/runs/{run_id}/events": {
    get: {
      parameters: { path: { run_id: string }; query: { after: number } };
      responses: Answer<RunEventPage>;
    };
  };
  "/v1/runs/{run_id}/cancel": {
    post: {
      parameters: { path: { run_id: string }; header: { "Idempotency-Key": string } };
      responses: { 202: { content: { "application/json": CancelAccepted } } };
    };
  };
}

export interface RunsApi {
  get(runId: string, signal?: AbortSignal): Promise<RunSnapshot>;
  /** The events after a sequence number. Zero asks for all of them. */
  getEvents(runId: string, after: number, signal?: AbortSignal): Promise<RunEventPage>;
  /** The same events as they happen, on one connection. */
  stream(
    runId: string,
    after: number,
    handlers: StreamHandlers,
    signal: AbortSignal,
  ): Promise<void>;
  /** Only asks: the run stops later. Reuse the key to retry the same request. */
  cancel(runId: string, idempotencyKey: string): Promise<CancelAccepted>;
}

export function createRunsApi(baseUrl: string): RunsApi {
  const client = createClient<ProposedPaths>({ baseUrl });
  const abortable = (signal?: AbortSignal) => (signal ? { signal } : {});
  return {
    get: async (runId, signal) => {
      const run = await unwrap(
        client.GET("/v1/runs/{run_id}", {
          params: { path: { run_id: runId } },
          ...abortable(signal),
        }),
        runSnapshotSchema,
        signal,
      );
      if (run.run_id !== runId) throw new ApiError("contract");
      return run;
    },
    getEvents: (runId, after, signal) =>
      unwrap(
        client.GET("/v1/runs/{run_id}/events", {
          params: { path: { run_id: runId }, query: { after } },
          ...abortable(signal),
        }),
        eventPageSchema,
        signal,
      ),
    stream: (...connection) => streamRunEvents(baseUrl, ...connection),
    cancel: (runId, idempotencyKey) =>
      unwrap(
        client.POST("/v1/runs/{run_id}/cancel", {
          params: { path: { run_id: runId }, header: { "Idempotency-Key": idempotencyKey } },
        }),
        cancelAcceptedSchema,
      ),
  };
}
