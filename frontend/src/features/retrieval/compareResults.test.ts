import { expect, it } from "vitest";

import type { RetrievalResult } from "../../api/proposed/retrieval";
import { findRetrievalResult } from "../../fixtures/retrieval";
import { compareRanks, findDifferences } from "./compareResults";

const read = (variant: string): RetrievalResult => {
  const result = findRetrievalResult("case_syn_fixture_01", "signed-referral", variant);
  if (!result) throw new Error("Missing fixture");
  return result;
};
const [lexical, dense] = [read("r0-bm25"), read("r1-dense")];

it("gives the change of rank by passage, and none to a passage of one list only", () => {
  expect(Object.fromEntries(compareRanks(lexical, dense))).toEqual({
    chunk_syn_fixture_note: { kind: "moved", places: -1, from: 1 },
    chunk_syn_fixture_message: { kind: "not-retrieved" },
    chunk_syn_fixture_signature: { kind: "moved", places: 2, from: 3 },
    chunk_syn_fixture_service: { kind: "same" },
    chunk_syn_fixture_request: { kind: "not-retrieved" },
    chunk_syn_fixture_service_date: { kind: "not-retrieved" },
  });
});

it("finds no difference between results of the same inputs", () => {
  expect(findDifferences(lexical.inputs, dense.inputs)).toEqual([]);
});

it.each([
  ["case_id", "other"],
  ["query_id", "other"],
  ["query_text", "other"],
  ["as_of", "2026-01-20T00:00:00Z"],
  ["backend", "other"],
  ["index_version", "other"],
  ["splitter_version", "other"],
  ["filter_version", 2],
  ["pool_limit", 10],
] as const)("finds another %s", (name, value) => {
  expect(findDifferences(lexical.inputs, { ...dense.inputs, [name]: value })).toEqual([
    { name, baseline: String(lexical.inputs[name]), challenger: String(value) },
  ]);
});
