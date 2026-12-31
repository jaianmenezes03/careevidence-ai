import type { RetrievalCandidate } from "../../api/proposed/retrieval";
import { failureText } from "./failureText";
import type { StageOutcome } from "./stages";

const decisions: Record<RetrievalCandidate["context"], string> = {
  in_context: "In the context",
  chunk_limit: "Left out: the context had the most passages allowed",
  token_limit: "Left out: the passage did not fit in the tokens left",
};

export function StageOutcomeText({ outcome }: { outcome: StageOutcome }) {
  switch (outcome.kind) {
    case "not-run":
      return <>Did not run</>;
    case "not-retrieved":
      return <>Not retrieved</>;
    case "failed":
      return <>Failed: {failureText(outcome.reason, outcome.elapsedMs)}</>;
    case "context":
      return <>{decisions[outcome.decision]}</>;
    case "ranked":
      return (
        <>
          Rank {outcome.rank}
          {outcome.score !== undefined && (
            <span className="block text-secondary">
              Score {outcome.score === null ? "not recorded" : outcome.score.toFixed(4)}
            </span>
          )}
        </>
      );
  }
}
