import { Link } from "react-router";

import { useApi } from "../../api/ApiContext";
import { ScreenMessage } from "../../app/ScreenMessage";
import { CASES_PATH, REPLAY_PATH } from "../../app/screens";

const link = "inline-flex min-h-11 items-center text-forest underline";

export function ChooseRun() {
  const { recording } = useApi();
  return (
    <ScreenMessage title="Live execution" status="No run selected">
      <p>This screen follows one run. Start or open a run from its case.</p>
      <Link to={CASES_PATH} className={link}>
        Go to Cases
      </Link>
      {recording && (
        <Link to={REPLAY_PATH} className={link}>
          Open the recorded simulation
        </Link>
      )}
    </ScreenMessage>
  );
}
