import createClient from "openapi-fetch";

import { unwrap } from "../cases";
import { ApiError } from "../errors";
import { z } from "../zod";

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

const legSchema = z.enum(["lexical", "dense"]);

const candidateSchema = z.object({
  /** The same passage has the same ID in every variant of one index. */
  chunk_id: z.string(),
  rank: z.number(),
  /** Null when it was not recorded, never zero. */
  score: z.number().nullable(),
  /** Where each leg ranked it. A leg that did not find it has no entry. */
  placements: z
    .array(z.object({ leg: legSchema, rank: z.number().min(1), score: z.number() }))
    .min(1),
  /** The rank after the fusion, before a reranker. */
  pool_rank: z.number(),
  /** What the context builder did with it. */
  context: z.enum(["in_context", "chunk_limit", "token_limit"]),
  /** Null when there is no citation that can be opened. */
  evidence_id: z.string().nullable(),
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
    legs: z.array(legSchema),
    reranker_id: z.string().nullable(),
    /** Set when the reranker failed, so the order of the fusion was kept. */
    degradation: z
      .object({
        reason: z.enum(["timeout", "rate_limited", "runtime_error", "malformed_output"]),
        /** The only time that the backend measures today. */
        elapsed_ms: z.number(),
      })
      .nullable(),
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
  )
  // The stages must tell the same story as the final order.
  .refine(({ legs, reranker_id: reranker, degradation, score_method: method, candidates }) => {
    const reranked = reranker !== null && degradation === null;
    const poolRanks = new Set(candidates.map((item) => item.pool_rank));
    const places = candidates.flatMap((item) => item.placements);
    return (
      (reranker !== null || degradation === null) &&
      (method === "reranker") === reranked &&
      candidates.every((_, index) => poolRanks.has(index + 1)) &&
      (reranked || candidates.every((item) => item.pool_rank === item.rank)) &&
      places.every(({ leg }) => legs.includes(leg)) &&
      new Set(places.map(({ leg, rank }) => `${leg} ${String(rank)}`)).size === places.length &&
      candidates.every(
        ({ placements }) => new Set(placements.map(({ leg }) => leg)).size === placements.length,
      )
    );
  }, "Stages that do not fit the final order");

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
