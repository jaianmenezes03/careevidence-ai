// @vitest-environment node
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, expect, it } from "vitest";

import { findRetrievalResult, retrievalHandlers, retrievalOptions } from "../../fixtures/retrieval";
import { createRetrievalApi, type RetrievalApi, type RetrievalResult } from "./retrieval";

const request = {
  caseId: "case_syn_fixture_01",
  queryId: "signed-referral",
  variant: "r2-hybrid",
};
const server = setupServer(...retrievalHandlers);
let api: RetrievalApi;

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
  api = createRetrievalApi("http://api.test");
});
afterEach(() => {
  server.resetHandlers();
});
afterAll(() => {
  server.close();
});

it("reads every result that the options offer", async () => {
  const { cases, variants } = await api.options();
  for (const { case_id: caseId, queries } of cases) {
    for (const { query_id: queryId, text } of queries) {
      for (const { name: variant } of variants) {
        const result = await api.result({ caseId, queryId, variant });
        expect(result.inputs.query_text).toBe(text);
      }
    }
  }
  expect(cases).toEqual(retrievalOptions.cases);
});

it("answers a query of another case with not found", async () => {
  await expect(api.result({ ...request, caseId: "case_syn_fixture_02" })).rejects.toMatchObject({
    kind: "not-found",
  });
});

const result = findRetrievalResult(request.caseId, request.queryId, request.variant);
if (!result) throw new Error("Missing fixture");
const [first, second] = result.candidates;
if (!first || !second) throw new Error("Missing passages");

it.each<[string, RetrievalResult]>([
  ["a repeated passage", { ...result, candidates: [first, { ...first, rank: 2 }] }],
  ["ranks out of order", { ...result, candidates: [second, first] }],
  ["a hole in the ranks", { ...result, candidates: [first, { ...second, rank: 3 }] }],
  ["more passages than the limit", { ...result, inputs: { ...result.inputs, pool_limit: 1 } }],
  ["a leg that the variant does not use", { ...result, legs: ["dense"] }],
  [
    "two passages at one rank of a leg",
    {
      ...result,
      candidates: result.candidates.map((item) => ({
        ...item,
        placements: [{ leg: "dense" as const, rank: 1, score: 0.9 }],
      })),
    },
  ],
  [
    "a passage twice in a leg",
    {
      ...result,
      candidates: [
        {
          ...first,
          placements: [
            { leg: "dense", rank: 1, score: 0.9 },
            { leg: "dense", rank: 2, score: 0.8 },
          ],
        },
      ],
    },
  ],
  [
    "another order than the fusion, without a reranker",
    {
      ...result,
      candidates: [
        { ...first, pool_rank: 2 },
        { ...second, pool_rank: 1 },
      ],
    },
  ],
  ["scores of a reranker that it does not have", { ...result, score_method: "reranker" }],
  [
    "a failure of a reranker that it does not have",
    { ...result, degradation: { reason: "timeout", elapsed_ms: 1 } },
  ],
  ["another variant", { ...result, variant: "r0-bm25" }],
  ["another case", { ...result, inputs: { ...result.inputs, case_id: "case_syn_fixture_02" } }],
  ["another query", { ...result, inputs: { ...result.inputs, query_id: "service-date" } }],
])("refuses a result with %s", async (_, body) => {
  server.use(http.get("*/v1/sandbox/retrieval/result", () => HttpResponse.json(body)));
  await expect(api.result(request)).rejects.toMatchObject({ kind: "contract" });
});
