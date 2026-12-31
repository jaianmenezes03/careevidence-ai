import { Link, useSearchParams } from "react-router";

import { useApi } from "../../api/ApiContext";
import { ScreenMessage } from "../../app/ScreenMessage";
import { CHOOSE_RUN_PATH, RUN_PARAM, type Screen } from "../../app/screens";
import { UnavailableScreen } from "../../app/UnavailableScreen";
import { inlineLink } from "../../shared/ui/inlineLink";
import { RunCost } from "./RunCost";

export function UsageScreen(screen: Screen) {
  const { usage } = useApi();
  const [params] = useSearchParams();
  const runId = params.get(RUN_PARAM);
  if (!usage) return <UnavailableScreen {...screen} />;
  if (!runId) {
    return (
      <ScreenMessage title={screen.title} status="No run selected">
        <p>This screen shows the cost of one run. Open it from the run.</p>
        <p>Routes and their comparison are not available yet.</p>
        <Link to={CHOOSE_RUN_PATH} className={inlineLink}>
          Go to Live execution
        </Link>
      </ScreenMessage>
    );
  }
  return <RunCost key={runId} api={usage} title={screen.title} runId={runId} />;
}
