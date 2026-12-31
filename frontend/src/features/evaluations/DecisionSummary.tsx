import { HELD_OUT_SPLIT } from "../../api/proposed/evaluationParts";
import type { Evaluation } from "../../api/proposed/evaluations";
import { LongId } from "../../shared/ui/LongId";
import { Timestamp } from "../../shared/ui/Timestamp";
import { DecisionBadges } from "./DecisionBadges";
import { blockerTexts, decisionTexts } from "./labels";

/** The answer first, then why, then exactly what it was based on. */
export function DecisionSummary({ evaluation }: { evaluation: Evaluation }) {
  const { decision } = evaluation;
  const { refused_by: refused, undecided, blockers } = decision;
  return (
    <section aria-labelledby="decision" className="mb-8">
      <h2 id="decision" className="mb-2 break-words">
        <LongId>{decision.candidate_id}</LongId>
      </h2>
      <DecisionBadges status={decision.status} origin={decision.origin} />
      <p className="my-3">{decisionTexts[decision.status]}</p>
      {blockers.length > 0 && (
        <>
          <h3 className="mb-1">Why nobody can be approved here</h3>
          <ul className="mb-3 list-disc pl-5">
            {blockers.map((blocker) => (
              <li key={blocker}>{blockerTexts[blocker]}</li>
            ))}
          </ul>
        </>
      )}
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2 [&_dd]:wrap-anywhere [&_dt]:text-secondary">
        <dt>Failed gates</dt>
        <dd>{refused.join(", ") || "None"}</dd>
        <dt>Inconclusive gates</dt>
        <dd>{undecided.join(", ") || "None"}</dd>
        <dt>Dataset</dt>
        <dd>
          {decision.dataset_version}, split {decision.split}
        </dd>
        <dt>Policy</dt>
        <dd>
          {decision.policy_id}, version {decision.policy_version}, {decision.policy_status}
        </dd>
        <dt>Evaluated</dt>
        <dd>
          <Timestamp value={evaluation.evaluated_at} />
        </dd>
      </dl>
      {decision.split === HELD_OUT_SPLIT && (
        <p className="mt-3">This split is locked, so this page names none of its cases.</p>
      )}
      <details className="mt-3">
        <summary className="min-h-6 cursor-pointer text-forest pointer-coarse:min-h-11">
          Hashes of what was decided
        </summary>
        <dl className="mt-2 grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2 [&_dd]:break-all [&_dt]:text-secondary">
          <dt>Candidate</dt>
          <dd>{decision.candidate_sha256}</dd>
          <dt>Policy</dt>
          <dd>{decision.policy_sha256}</dd>
          <dt>Plan</dt>
          <dd>{decision.plan_sha256}</dd>
          <dt>Results</dt>
          <dd>{decision.results_sha256}</dd>
        </dl>
      </details>
    </section>
  );
}
