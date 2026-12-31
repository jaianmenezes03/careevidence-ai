import type { ComparisonOutcome, Estimate } from "../../api/proposed/evaluationComparison";
import { Badge } from "../../shared/ui/Badge";
import { IntervalDrawing } from "./IntervalDrawing";
import { formatGain, formatScore, noEstimateTexts, obstacleTexts } from "./labels";

interface MetricOutcomeProps {
  outcome: ComparisonOutcome;
  /** Of the scale that all the drawings share. */
  limit: number;
}

/** A gain with its interval, or the reason why there is none. */
export function MetricOutcome({ outcome, limit }: MetricOutcomeProps) {
  switch (outcome.kind) {
    case "estimate":
      return <EstimateDetails estimate={outcome} limit={limit} />;
    case "no_estimate":
      return (
        <>
          <Badge tone="warning">No estimate</Badge>
          <p className="mt-1">{noEstimateTexts[outcome.reason]}</p>
          <Sample {...outcome} />
        </>
      );
    case "not_comparable":
      return (
        <>
          <Badge tone="warning">Not comparable</Badge>
          <p className="mt-1">
            {outcome.obstacles.map((obstacle) => obstacleTexts[obstacle]).join(". ")}.
          </p>
        </>
      );
  }
}

function EstimateDetails({ estimate, limit }: { estimate: Estimate; limit: number }) {
  const { gain, low, high, p_value, adjusted_p_value, won } = estimate;
  return (
    <>
      <Badge tone={won ? "success" : "neutral"}>{won ? "Better" : "Not proven better"}</Badge>
      <IntervalDrawing estimate={estimate} limit={limit} />
      <p>
        Gain {formatGain(gain)}, interval from {formatGain(low)} to {formatGain(high)}
      </p>
      <p>{intervalText(estimate)}</p>
      <p>
        Corrected p-value {formatScore(adjusted_p_value)}
        <span className="text-secondary">, {formatScore(p_value)} before the correction</span>
      </p>
      <Sample {...estimate} />
    </>
  );
}

function intervalText({ low, high }: Estimate): string {
  if (low === high) return "Every group had the same gain, which is not a proof of certainty";
  if (low > 0) return "The whole interval is above zero";
  return high < 0 ? "The whole interval is below zero" : "The interval includes zero";
}

function Sample({ clusters, pairs }: { clusters: number; pairs: number }) {
  return (
    <p className="text-secondary">
      {clusters} independent groups, {pairs} pairs of scores
    </p>
  );
}
