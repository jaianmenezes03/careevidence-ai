import { Link, useParams, useSearchParams } from "react-router";

import { useApi } from "../../api/ApiContext";
import { ScreenMessage } from "../../app/ScreenMessage";
import { CASES_PATH, RUN_PARAM, type Screen } from "../../app/screens";
import { UnavailableScreen } from "../../app/UnavailableScreen";
import { inlineLink } from "../../shared/ui/inlineLink";
import { EvidenceMap } from "./EvidenceMap";

export function MapScreen(screen: Screen) {
  const { evidenceGraph } = useApi();
  const { caseId = "" } = useParams();
  const [params] = useSearchParams();
  const runId = params.get(RUN_PARAM);
  if (!evidenceGraph) return <UnavailableScreen {...screen} />;
  if (!runId) {
    return (
      <ScreenMessage title={screen.title} status="No run selected">
        <p>A map belongs to one run. Open it from the evidence review of its case.</p>
        <Link to={CASES_PATH} className={inlineLink}>
          Go to Cases
        </Link>
      </ScreenMessage>
    );
  }
  return (
    <EvidenceMap
      key={`${caseId}/${runId}`}
      api={evidenceGraph}
      title={screen.title}
      caseId={caseId}
      runId={runId}
    />
  );
}
