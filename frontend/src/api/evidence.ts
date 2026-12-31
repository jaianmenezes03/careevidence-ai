import createClient from "openapi-fetch";
import { z } from "zod";

import { unwrap } from "./cases";
import type { components, paths } from "./generated/schema";

type EvidenceDTO = components["schemas"]["EvidenceDTO"];
export type PageLocator = components["schemas"]["PageLocatorDTO"];

const pageLocatorSchema = z.object({
  kind: z.literal("page"),
  page: z.number(),
  /** Left, top, right and bottom, 0 to 1, on the page as shown. */
  box: z.tuple([z.number(), z.number(), z.number(), z.number()]),
  /** Row and column, when the text is in a table. */
  cell: z.tuple([z.number(), z.number()]).nullable(),
  /** Characters inside the text block, or inside the cell. */
  span: z.tuple([z.number(), z.number()]),
}) satisfies z.ZodType<PageLocator>;

const locatorSchema = z.discriminatedUnion("kind", [
  pageLocatorSchema,
  /** The exact version of a record, and the value inside it. */
  z.object({ kind: z.literal("fhir"), reference: z.string(), json_pointer: z.string() }),
  z.object({
    kind: z.literal("policy"),
    policy_id: z.string(),
    revision: z.string(),
    section: z.string(),
    effective_from: z.string(),
  }),
]);

const evidenceSchema = z.object({
  evidence_id: z.string(),
  source_id: z.string(),
  /** Null until documents have a stored title. */
  source_title: z.string().nullable(),
  source_version: z.string(),
  source_sha256: z.string(),
  quote: z.string(),
  /** Null when the source does not say. */
  recorded_at: z.string().nullable(),
  effective_at: z.string().nullable(),
  /** The version of the same source that this one replaced. */
  supersedes: z.string().nullable(),
  locator: locatorSchema,
}) satisfies z.ZodType<EvidenceDTO>;

export type Evidence = z.infer<typeof evidenceSchema>;
export type Locator = Evidence["locator"];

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

export function createEvidenceApi(
  baseUrl: string,
  headers: Record<string, string> = {},
): EvidenceApi {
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
        evidenceSchema,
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
