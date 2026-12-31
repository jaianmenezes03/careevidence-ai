import { http, HttpResponse } from "msw";

import type { EvaluationFailures } from "../api/proposed/evaluationFailures";
import type { Decision, Evaluation, EvaluationSummary } from "../api/proposed/evaluations";
import clean from "./evaluations/clean.json";
import lateContext from "./evaluations/late_context.json";
import partial from "./evaluations/partial.json";
import { createComparisons } from "./evaluationComparisons";
import { fixtureFailures } from "./evaluationFailures";
import { problem } from "./handlers";

// The decisions are what the release command printed for the simulated candidates of
// evals/fixtures/candidates/. To write them again after a change of the gates:
//   uv run python -m careevidence.evaluation.release evals/fixtures/candidates/clean
// The third one, "partial", is not in that folder. It is the output for the results of "clean" with
// one passage not found and one output that nobody could read, to show failures of both kinds.
// The IDs and the times of the evaluations are hand-written.

const directions: Evaluation["directions"] = {
  "scope.validity": "higher",
  "citation.validity": "higher",
  "temporal.validity": "higher",
  "temporal.policy_applicability": "higher",
  "temporal.context_validity": "higher",
  "temporal.ranking_validity": "higher",
  "schema.validity": "higher",
  "retrieval.recall_at_k": "higher",
  "retrieval.ndcg_at_k": "higher",
  "requirements.f1_macro": "higher",
  "requirements.missing_recall": "higher",
  "abstention.missed": "lower",
  "abstention.needless": "lower",
};

export const fixtureEvaluations: Evaluation[] = [
  {
    evaluation_id: "eval_syn_fixture_late_context",
    evaluated_at: "2026-01-20T09:30:00Z",
    decision: lateContext as Decision,
    directions,
  },
  {
    evaluation_id: "eval_syn_fixture_clean",
    evaluated_at: "2026-01-19T15:00:00Z",
    decision: clean as Decision,
    directions,
  },
  {
    evaluation_id: "eval_syn_fixture_partial",
    evaluated_at: "2026-01-18T11:10:00Z",
    decision: partial as Decision,
    directions,
  },
];

export const summarize = ({
  evaluation_id,
  evaluated_at,
  decision: { candidate_id, dataset_version, split, origin, status },
}: Evaluation): EvaluationSummary => ({
  evaluation_id,
  evaluated_at,
  candidate_id,
  dataset_version,
  split,
  origin,
  status,
});

export const fixtureComparisons = createComparisons(fixtureEvaluations);

export const failuresOf = ({ evaluation_id, decision }: Evaluation): EvaluationFailures => ({
  evaluation_id,
  candidate_id: decision.candidate_id,
  split: decision.split,
  items: fixtureFailures[evaluation_id] ?? [],
});

export const evaluationHandlers = [
  http.get("*/v1/evaluations", () =>
    HttpResponse.json({ items: fixtureEvaluations.map(summarize) }),
  ),
  http.get("*/v1/evaluations/:evaluationId/comparison", ({ params, request }) => {
    const baselineId = new URL(request.url).searchParams.get("baseline");
    const found = fixtureComparisons.find(
      ({ baseline, challenger }) =>
        challenger.evaluation_id === params.evaluationId && baseline.evaluation_id === baselineId,
    );
    return found ? HttpResponse.json(found) : problem(404, "Not Found", "Evaluation not found.");
  }),
  http.get("*/v1/evaluations/:evaluationId/failures", ({ params }) => {
    const found = fixtureEvaluations.find((item) => item.evaluation_id === params.evaluationId);
    return found
      ? HttpResponse.json(failuresOf(found))
      : problem(404, "Not Found", "Evaluation not found.");
  }),
  http.get("*/v1/evaluations/:evaluationId", ({ params }) => {
    const found = fixtureEvaluations.find((item) => item.evaluation_id === params.evaluationId);
    return found ? HttpResponse.json(found) : problem(404, "Not Found", "Evaluation not found.");
  }),
];
