import createClient from "openapi-fetch";
import { z } from "zod";

import { unwrap } from "./cases";
import type { components, paths } from "./generated/schema";
import type { Evidence } from "./proposed/recordEvidence";

type EvidenceDTO = components["schemas"]["EvidenceDTO"];
export type PageLocator = components["schemas"]["PageLocatorDTO"];

export const pageLocatorSchema = z.object({
  kind: z.literal("page"),
  page: z.number(),
  /** Left, top, right and bottom, 0 to 1, on the page as shown. */
  box: z.tuple([z.number(), z.number(), z.number(), z.number()]),
  /** Row and column, when the text is in a table. */
  cell: z.tuple([z.number(), z.number()]).nullable(),
  /** Characters inside the text block, or inside the cell. */
  span: z.tuple([z.number(), z.number()]),
}) satisfies z.ZodType<PageLocator>;

export const evidenceSchema = z.object({
  evidence_id: z.string(),
  source_id: z.string(),
  /** Null until documents have a stored title. */
  source_title: z.string().nullable(),
  source_version: z.string(),
  source_sha256: z.string(),
  quote: z.string(),
  recorded_at: z.string(),
  effective_at: z.string().nullable(),
  /** The version of the same source that this one replaced. */
  supersedes: z.string().nullable(),
  locator: pageLocatorSchema,
}) satisfies z.ZodType<EvidenceDTO>;

/** Not "instanceof", which fails for a buffer made in another realm. */
export const contentSchema = z.custom<ArrayBuffer>(
  (value) => Object.prototype.toString.call(value) === "[object ArrayBuffer]",
);

export interface EvidenceApi {
  /**
   * "runId" is the run that the person is looking at, so its audit has this read (GAP-81). Null
   * outside a run: the read is still audited, but in no run.
   */
  get(evidenceId: string, runId: string | null, signal?: AbortSignal): Promise<Evidence>;
  /** The whole original of one exact version. */
  getContent(
    documentId: string,
    versionId: string,
    runId: string | null,
    signal?: AbortSignal,
  ): Promise<ArrayBuffer>;
}

interface EvidenceApiOptions {
  headers?: Record<string, string>;
  /** The fixture build also accepts the citations of records, which the API does not have yet. */
  schema?: z.ZodType<Evidence>;
}

export function createEvidenceApi(baseUrl: string, options: EvidenceApiOptions = {}): EvidenceApi {
  const { headers = {}, schema = evidenceSchema } = options;
  const client = createClient<paths>({ baseUrl, headers });
  const abortable = (signal?: AbortSignal) => (signal ? { signal } : {});
  const inRun = (runId: string | null) => (runId === null ? {} : { query: { run_id: runId } });
  return {
    get: (evidenceId, runId, signal) =>
      unwrap(
        client.GET("/v1/evidence/{evidence_id}", {
          params: { path: { evidence_id: evidenceId }, ...inRun(runId) },
          ...abortable(signal),
        }),
        schema,
        signal,
      ),
    getContent: (documentId, versionId, runId, signal) =>
      unwrap(
        client.GET("/v1/documents/{document_id}/versions/{version_id}/content", {
          params: { path: { document_id: documentId, version_id: versionId }, ...inRun(runId) },
          parseAs: "arrayBuffer",
          ...abortable(signal),
        }),
        contentSchema,
        signal,
      ),
  };
}
