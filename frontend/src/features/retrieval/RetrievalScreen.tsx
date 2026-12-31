import { useApi } from "../../api/ApiContext";
import type { Screen } from "../../app/screens";
import { UnavailableScreen } from "../../app/UnavailableScreen";
import { RetrievalLab } from "./RetrievalLab";

export function RetrievalScreen(screen: Screen) {
  const { retrieval } = useApi();
  if (!retrieval) return <UnavailableScreen {...screen} />;
  return <RetrievalLab api={retrieval} title={screen.title} />;
}
