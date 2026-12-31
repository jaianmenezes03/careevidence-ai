import createClient from "openapi-fetch";

import { unwrap } from "./cases";
import type { components, paths } from "./generated/schema";
import type { Evidence } from "./proposed/recordEvidence";
import { z } from "./zod";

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
  get(evidenceId: string, signal?: AbortSignal): Promise<Evidence>;
  /** The whole original of one exact version. */
  getContent(documentId: string, versionId: string, signal?: AbortSignal): Promise<ArrayBuffer>;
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
  return {
    get: (evidenceId, signal) =>
      unwrap(
        client.GET("/v1/evidence/{evidence_id}", {
          params: { path: { evidence_id: evidenceId } },
          ...abortable(signal),
        }),
        schema,
        signal,
      ),
    getContent: (documentId, versionId, signal) =>
      unwrap(
        client.GET("/v1/documents/{document_id}/versions/{version_id}/content", {
          params: { path: { document_id: documentId, version_id: versionId } },
          parseAs: "arrayBuffer",
          ...abortable(signal),
        }),
        contentSchema,
        signal,
      ),
  };
}
