import createClient from "openapi-fetch";
import { z } from "zod";

import { unwrap } from "../cases";
import { ApiError } from "../errors";
import { type RunSnapshot, runSnapshotSchema } from "./runEvents";

// The state of a run (GAP-14) and its events by polling (GAP-40). Only the fixture build creates
// this client. operations.test.ts fails when one of the endpoints becomes real.

const eventPageSchema = z.object({
  /** In order. Read one by one with parseRunEvent, so one bad event does not hide the others. */
  items: z.array(z.unknown()),
  /** The server has more events after these. */
  has_more: z.boolean(),
});

export type RunEventPage = z.infer<typeof eventPageSchema>;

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
}

export interface RunsApi {
  get(runId: string, signal?: AbortSignal): Promise<RunSnapshot>;
  /** The events after a sequence number. Zero asks for all of them. */
  getEvents(runId: string, after: number, signal?: AbortSignal): Promise<RunEventPage>;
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
  };
}
