import { useParams } from "react-router";

import { useApi } from "../../api/ApiContext";
import type { Screen } from "../../app/screens";
import { UnavailableScreen } from "../../app/UnavailableScreen";
import { RunDetails } from "./RunDetails";

export function RunScreen(screen: Screen) {
  const { runs } = useApi();
  const { runId = "" } = useParams();
  if (!runs) return <UnavailableScreen {...screen} />;
  return <RunDetails key={runId} api={runs} title={screen.title} runId={runId} />;
}
