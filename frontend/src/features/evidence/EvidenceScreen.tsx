import { Link, useParams, useSearchParams } from "react-router";

import { useApi } from "../../api/ApiContext";
import { ScreenMessage } from "../../app/ScreenMessage";
import { CASES_PATH, type Screen } from "../../app/screens";
import { UnavailableScreen } from "../../app/UnavailableScreen";
import { DraftReview } from "./DraftReview";

const RUN_PARAM = "run";

export function EvidenceScreen(screen: Screen) {
  const { drafts } = useApi();
  const { caseId = "" } = useParams();
  const [params] = useSearchParams();
  const runId = params.get(RUN_PARAM);
  if (!drafts) return <UnavailableScreen {...screen} />;
  if (!runId) {
    return (
      <ScreenMessage title={screen.title} status="No run selected">
        <p>A draft belongs to one run. Open this screen with the run in the address.</p>
        <Link
          to={CASES_PATH}
          className="inline-flex min-h-11 items-center text-forest underline underline-offset-4"
        >
          Go to Cases
        </Link>
      </ScreenMessage>
    );
  }
  return (
    <DraftReview
      // What someone writes for one run must never appear in another.
      key={`${caseId}/${runId}`}
      api={drafts}
      title={screen.title}
      caseId={caseId}
      runId={runId}
    />
  );
}
