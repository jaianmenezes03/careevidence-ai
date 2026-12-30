import createClient from "openapi-fetch";
import { z } from "zod";

import { unwrap } from "../cases";
import { ApiError } from "../errors";

// Recorded searches of the retrieval laboratory (GAP-51). The browser only chooses from a closed
// list, and never sends the text of a query. Only the fixture build creates this client.
// operations.test.ts fails when one of the endpoints becomes real.

const optionsSchema = z.object({
  cases: z.array(
    z.object({
      case_id: z.string(),
      queries: z.array(z.object({ query_id: z.string(), text: z.string() })),
    }),
  ),
  variants: z.array(z.object({ name: z.string() })),
});

/** Everything that must be equal before two rankings can be compared. */
const inputsSchema = z.object({
  case_id: z.string(),
  query_id: z.string(),
  query_text: z.string(),
  /** Which versions of the sources the search could see. */
  as_of: z.string(),
  backend: z.string(),
  index_version: z.string(),
  splitter_version: z.string(),
  filter_version: z.number(),
  /** The most passages that a variant keeps. A passage below it counts as not retrieved. */
  pool_limit: z.number(),
});

const candidateSchema = z.object({
  /** The same passage has the same ID in every variant of one index. */
  chunk_id: z.string(),
  rank: z.number(),
  /** Null when it was not recorded, never zero. */
  score: z.number().nullable(),
  source_id: z.string(),
  source_title: z.string().nullable(),
  source_version: z.string(),
  quote: z.string(),
});

const resultSchema = z
  .object({
    inputs: inputsSchema,
    variant: z.string(),
    /** Hash of the variant file, so a result never belongs to an edited variant. */
    config_sha256: z.string(),
    legs: z.array(z.enum(["lexical", "dense"])),
    reranker_id: z.string().nullable(),
    /** What the scores are. They only order the passages of this result. */
    score_method: z.enum(["rrf", "reranker"]),
    candidates: z.array(candidateSchema),
  })
  // A broken ranking is refused whole, because every change of rank would be wrong.
  .refine(
    ({ inputs, candidates }) =>
      candidates.length <= inputs.pool_limit &&
      new Set(candidates.map((item) => item.chunk_id)).size === candidates.length &&
      candidates.every((item, index) => item.rank === index + 1),
    "Repeated passages, ranks out of order, or more passages than the limit",
  );

export type RetrievalOptions = z.infer<typeof optionsSchema>;
export type RetrievalInputs = z.infer<typeof inputsSchema>;
export type RetrievalCandidate = z.infer<typeof candidateSchema>;
export type RetrievalResult = z.infer<typeof resultSchema>;

export interface RetrievalRequest {
  caseId: string;
  queryId: string;
  variant: string;
}

interface ProposedPaths {
  "/v1/sandbox/retrieval": {
    get: {
      responses: { 200: { content: { "application/json": RetrievalOptions } } };
    };
  };
  "/v1/sandbox/retrieval/result": {
    get: {
      parameters: { query: { case_id: string; query_id: string; variant: string } };
      responses: { 200: { content: { "application/json": RetrievalResult } } };
    };
  };
}

export interface RetrievalApi {
  /** The cases, queries and variants that this person can choose. */
  options(signal?: AbortSignal): Promise<RetrievalOptions>;
  /** Refuses a result of another case, query or variant. */
  result(request: RetrievalRequest, signal?: AbortSignal): Promise<RetrievalResult>;
}

export function createRetrievalApi(baseUrl: string): RetrievalApi {
  const client = createClient<ProposedPaths>({ baseUrl });
  const abortable = (signal?: AbortSignal) => (signal ? { signal } : {});
  return {
    options: (signal) =>
      unwrap(client.GET("/v1/sandbox/retrieval", abortable(signal)), optionsSchema, signal),
    result: async ({ caseId, queryId, variant }, signal) => {
      const result = await unwrap(
        client.GET("/v1/sandbox/retrieval/result", {
          params: { query: { case_id: caseId, query_id: queryId, variant } },
          ...abortable(signal),
        }),
        resultSchema,
        signal,
      );
      const { inputs } = result;
      if (inputs.case_id !== caseId || inputs.query_id !== queryId || result.variant !== variant) {
        throw new ApiError("contract");
      }
      return result;
    },
  };
}
