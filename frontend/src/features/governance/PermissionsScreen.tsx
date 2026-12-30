import { Link, useSearchParams } from "react-router";

import { ScreenMessage } from "../../app/ScreenMessage";
import { CASES_PATH, RUN_PARAM, type Screen } from "../../app/screens";
import { inlineLink } from "../../shared/ui/inlineLink";
import { RunPermissionsView } from "./RunPermissionsView";

export function PermissionsScreen(screen: Screen) {
  const [params] = useSearchParams();
  const runId = params.get(RUN_PARAM);
  if (!runId) {
    return (
      <ScreenMessage title={screen.title} status="No run selected">
        <p>This screen shows what one run may do. Open it from the details of its case.</p>
        <Link to={CASES_PATH} className={inlineLink}>
          Go to Cases
        </Link>
      </ScreenMessage>
    );
  }
  return <RunPermissionsView key={runId} title={screen.title} runId={runId} />;
}
