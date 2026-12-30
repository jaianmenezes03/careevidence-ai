import createClient from "openapi-fetch";

import { unwrap } from "../cases";
import { ApiError } from "../errors";
import { z } from "../zod";

// Who read what in one run (GAP-81). The names follow the table audit_event of the backend. Only
// the fixture build creates this client. operations.test.ts fails when the endpoint becomes real.

const PAGE_SIZE = 10;

export const auditOutcomes = ["allowed", "denied", "invalid"] as const;

/** An open code. Text with spaces is refused, because it could be a message or a name. */
export const auditCodeSchema = z.string().regex(/^[A-Za-z0-9_.-]{1,64}$/);

// Any other field of an event is dropped here, so the screen never has it.
const eventSchema = z.object({
  audit_id: z.string().min(1),
  created_at: z.string(),
  actor_id: auditCodeSchema,
  action: auditCodeSchema,
  /** An opaque ID, or "document/version". */
  resource_ref: z.string().regex(/^\S{1,128}$/),
  outcome: z.enum(auditOutcomes),
  reason: auditCodeSchema.nullable(),
  /** The request ID, the same as in the logs of the server. */
  correlation_id: z.string().regex(/^\S{1,64}$/),
});

export const auditPageSchema = z
  .object({
    run_id: z.string(),
    /** The newest first. */
    items: z.array(eventSchema),
    /** The cursor of the next page, or null on the last one. */
    next_after: z.string().min(1).nullable(),
  })
  .refine(
    ({ items }) => new Set(items.map(({ audit_id }) => audit_id)).size === items.length,
    "An event appears twice in one page",
  );

export type AuditEvent = z.infer<typeof eventSchema>;
export type AuditOutcome = AuditEvent["outcome"];
export type AuditPage = z.infer<typeof auditPageSchema>;

export interface AuditFilter {
  action?: string;
  outcome?: AuditOutcome;
}

interface AuditQuery extends AuditFilter {
  limit: number;
  after?: string;
}

interface ProposedPaths {
  "/v1/runs/{run_id}/audit-events": {
    get: {
      parameters: { path: { run_id: string }; query: AuditQuery };
      responses: { 200: { content: { "application/json": AuditPage } } };
    };
  };
}

export interface AuditApi {
  /** Refuses the events of another run, and a page that does not follow the filter. */
  list(
    runId: string,
    filter: AuditFilter,
    after: string | null,
    signal?: AbortSignal,
  ): Promise<AuditPage>;
}

export function createAuditApi(baseUrl: string): AuditApi {
  const client = createClient<ProposedPaths>({ baseUrl });
  return {
    list: async (runId, filter, after, signal) => {
      const page = await unwrap(
        client.GET("/v1/runs/{run_id}/audit-events", {
          params: {
            path: { run_id: runId },
            query: { ...filter, limit: PAGE_SIZE, ...(after === null ? {} : { after }) },
          },
          ...(signal ? { signal } : {}),
        }),
        auditPageSchema,
        signal,
      );
      const fits = page.items.every(
        ({ action, outcome }) =>
          (filter.action === undefined || action === filter.action) &&
          (filter.outcome === undefined || outcome === filter.outcome),
      );
      // The same cursor again would ask for the same page forever.
      const moves = page.next_after === null || page.next_after !== after;
      if (page.run_id !== runId || !fits || !moves) throw new ApiError("contract");
      return page;
    },
  };
}
