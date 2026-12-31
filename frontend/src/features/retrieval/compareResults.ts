import type { RetrievalInputs, RetrievalResult } from "../../api/proposed/retrieval";

export const inputLabels: Record<keyof RetrievalInputs, string> = {
  case_id: "Case",
  query_id: "Query ID",
  query_text: "Query",
  as_of: "Sources as of",
  backend: "Search engine",
  index_version: "Index version",
  splitter_version: "Splitter version",
  filter_version: "Access filter version",
  pool_limit: "Most passages kept",
};

export interface InputDifference {
  name: keyof RetrievalInputs;
  baseline: string;
  challenger: string;
}

/** What makes the comparison unfair. Empty when both variants searched the same thing. */
export function findDifferences(
  baseline: RetrievalInputs,
  challenger: RetrievalInputs,
): InputDifference[] {
  return (Object.keys(inputLabels) as (keyof RetrievalInputs)[])
    .filter((name) => baseline[name] !== challenger[name])
    .map((name) => ({
      name,
      baseline: String(baseline[name]),
      challenger: String(challenger[name]),
    }));
}

/** How the rank of a passage changed from the baseline to the challenger. */
export type RankChange =
  | { kind: "not-retrieved" }
  | { kind: "same" }
  /** Positive when the passage is higher in the challenger. */
  | { kind: "moved"; places: number; from: number };

/** Joins two rankings of the same inputs by passage. A passage of one list only has no change. */
export function compareRanks(
  baseline: RetrievalResult,
  challenger: RetrievalResult,
): Map<string, RankChange> {
  const before = new Map(baseline.candidates.map((item) => [item.chunk_id, item.rank]));
  const after = new Map(challenger.candidates.map((item) => [item.chunk_id, item.rank]));
  const change = (id: string): RankChange => {
    const [from, to] = [before.get(id), after.get(id)];
    if (from === undefined || to === undefined) return { kind: "not-retrieved" };
    return from === to ? { kind: "same" } : { kind: "moved", places: from - to, from };
  };
  return new Map([...before.keys(), ...after.keys()].map((id) => [id, change(id)]));
}
