import type { RetrievalCandidate, RetrievalResult } from "../../api/proposed/retrieval";

type Leg = RetrievalResult["legs"][number];
export type FailureReason = NonNullable<RetrievalResult["degradation"]>["reason"];

export type StageOutcome =
  | { kind: "not-run" }
  /** The stage ran, and this passage is not in what it kept. */
  | { kind: "not-retrieved" }
  | { kind: "ranked"; rank: number; score?: number | null }
  | { kind: "failed"; reason: FailureReason; elapsedMs: number }
  | { kind: "context"; decision: RetrievalCandidate["context"] };

export const stageNames = ["lexical", "dense", "fusion", "reranker", "context"] as const;
export type StageName = (typeof stageNames)[number];

/** What each stage of one variant did with a passage, only from what the server recorded. */
export function readStages(
  result: RetrievalResult,
  chunkId: string,
): Record<StageName, StageOutcome> {
  const candidate = result.candidates.find((item) => item.chunk_id === chunkId);
  const leg = (name: Leg): StageOutcome => {
    if (!result.legs.includes(name)) return { kind: "not-run" };
    const place = candidate?.placements.find((item) => item.leg === name);
    return place
      ? { kind: "ranked", rank: place.rank, score: place.score }
      : { kind: "not-retrieved" };
  };
  const reranker = (): StageOutcome => {
    const { reranker_id: id, degradation } = result;
    if (id === null) return { kind: "not-run" };
    if (degradation) {
      return {
        kind: "failed",
        reason: degradation.reason,
        elapsedMs: degradation.elapsed_ms,
      };
    }
    return candidate
      ? { kind: "ranked", rank: candidate.rank, score: candidate.score }
      : { kind: "not-retrieved" };
  };
  return {
    lexical: leg("lexical"),
    dense: leg("dense"),
    fusion: candidate ? { kind: "ranked", rank: candidate.pool_rank } : { kind: "not-retrieved" },
    reranker: reranker(),
    context: candidate
      ? { kind: "context", decision: candidate.context }
      : { kind: "not-retrieved" },
  };
}
