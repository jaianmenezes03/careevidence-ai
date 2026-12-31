import type { EvaluationComparison } from "../../api/proposed/evaluationComparison";
import { Badge } from "../../shared/ui/Badge";
import { LongId } from "../../shared/ui/LongId";
import { blockerTexts, formatScore, originLabels } from "./labels";

/** A challenger is confirmed only on this split (ADR-012). */
const CONFIRMATION_SPLIT = "confirmation";

/** What was compared and by which plan, before any gain. */
export function ComparisonSummary({ comparison }: { comparison: EvaluationComparison }) {
  const { baseline, challenger, plan, metrics } = comparison;
  const sides = [
    ["Challenger", challenger],
    ["Baseline", baseline],
  ] as const;
  const simulated = sides.some(([, side]) => side.origin === "simulated");
  const confirms = sides.every(([, side]) => side.split === CONFIRMATION_SPLIT);
  return (
    <section aria-labelledby="comparison" className="mb-8">
      <h2 id="comparison" className="mb-2">
        Comparison
      </h2>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2 [&_dd]:wrap-anywhere [&_dt]:text-secondary">
        {sides.map(([label, side]) => (
          <div key={label} className="contents">
            <dt>{label}</dt>
            <dd>
              <LongId>{side.candidate_id}</LongId>{" "}
              <Badge tone={side.origin === "simulated" ? "info" : "neutral"}>
                {originLabels[side.origin]}
              </Badge>
              <span className="block text-secondary">
                Dataset {side.dataset_version}, split {side.split}
              </span>
            </dd>
          </div>
        ))}
        <dt>Plan</dt>
        <dd>
          At least {plan.minimum_clusters} independent groups of cases, and{" "}
          {plan.resamples.toLocaleString("en-US")} resamples with seed {plan.seed}
        </dd>
        <dt>To be better</dt>
        <dd>
          The whole interval above zero, and a corrected p-value of at most{" "}
          {formatScore(plan.alpha)}
        </dd>
        <dt>Correction</dt>
        <dd>
          For {plan.comparisons} planned comparisons
          {metrics.length < plan.comparisons &&
            `, of which this page shows ${String(metrics.length)}`}
          . The intervals are not corrected
        </dd>
      </dl>
      {simulated && <p className="mt-3">{blockerTexts.simulated_results}</p>}
      {!confirms && (
        <p className="mt-3">
          This is not the confirmation split, so a gain here does not allow a promotion.
        </p>
      )}
    </section>
  );
}
