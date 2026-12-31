import { Link, useSearchParams } from "react-router";

import { useApi } from "../../api/ApiContext";
import { ScreenMessage } from "../../app/ScreenMessage";
import { CHOOSE_RUN_PATH, RUN_PARAM, type Screen } from "../../app/screens";
import { UnavailableScreen } from "../../app/UnavailableScreen";
import { inlineLink } from "../../shared/ui/inlineLink";
import { RunPermissionsView } from "./RunPermissionsView";

export function PermissionsScreen(screen: Screen) {
  const { permissions } = useApi();
  const [params] = useSearchParams();
  const runId = params.get(RUN_PARAM);
  if (!permissions) return <UnavailableScreen {...screen} />;
  if (!runId) {
    return (
      <ScreenMessage title={screen.title} status="No run selected">
        <p>This screen shows what one run may do. Open it from the run.</p>
        <Link to={CHOOSE_RUN_PATH} className={inlineLink}>
          Go to Live execution
        </Link>
      </ScreenMessage>
    );
  }
  return <RunPermissionsView key={runId} api={permissions} title={screen.title} runId={runId} />;
}
