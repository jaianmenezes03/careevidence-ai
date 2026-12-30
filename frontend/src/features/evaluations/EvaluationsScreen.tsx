import { useSearchParams } from "react-router";

import { useApi } from "../../api/ApiContext";
import type { EvaluationsApi } from "../../api/proposed/evaluations";
import type { Screen } from "../../app/screens";
import { UnavailableScreen } from "../../app/UnavailableScreen";
import { useDocumentTitle } from "../../shared/useDocumentTitle";
import { ComparisonDetails } from "./ComparisonDetails";
import { BASELINE_PARAM, EVALUATION_PARAM } from "./evaluationAddress";
import { EvaluationDetails } from "./EvaluationDetails";
import { EvaluationFailuresView } from "./EvaluationFailuresView";
import { EvaluationList } from "./EvaluationList";
import { FAILURES_VIEW, VIEW_PARAM } from "./failureAddress";

export function EvaluationsScreen(screen: Screen) {
  const { evaluations } = useApi();
  if (!evaluations) return <UnavailableScreen {...screen} />;
  return <EvaluationStudio api={evaluations} title={screen.title} />;
}

function EvaluationStudio({ api, title }: { api: EvaluationsApi; title: string }) {
  useDocumentTitle(title);
  const [params] = useSearchParams();
  const evaluationId = params.get(EVALUATION_PARAM);
  const baselineId = params.get(BASELINE_PARAM);
  return (
    <div>
      <h1 className="mb-2">{title}</h1>
      <p className="mb-4 text-secondary">
        What the release gates say about a candidate. The API does not provide it yet, and no real
        candidate was evaluated.
      </p>
      {evaluationId && baselineId !== null ? (
        <ComparisonDetails api={api} evaluationId={evaluationId} baselineId={baselineId} />
      ) : evaluationId && params.get(VIEW_PARAM) === FAILURES_VIEW ? (
        <EvaluationFailuresView key={evaluationId} api={api} evaluationId={evaluationId} />
      ) : evaluationId ? (
        <EvaluationDetails key={evaluationId} api={api} evaluationId={evaluationId} />
      ) : (
        <EvaluationList api={api} />
      )}
    </div>
  );
}
