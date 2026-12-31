import { useApi } from "../../api/ApiContext";
import type { Recording } from "../../api/proposed/runEvents";
import type { Screen } from "../../app/screens";
import { UnavailableScreen } from "../../app/UnavailableScreen";
import { Badge } from "../../shared/ui/Badge";
import { useDocumentTitle } from "../../shared/useDocumentTitle";
import { EventList } from "./EventList";
import { stateAt } from "./replay";
import { ReplayControls } from "./ReplayControls";
import { RunSummary } from "./RunSummary";
import { TaskTimeline } from "./TaskTimeline";
import { useReplay } from "./useReplay";

export function ReplayScreen(screen: Screen) {
  const { recording } = useApi();
  if (!recording) return <UnavailableScreen {...screen} />;
  return <Replay title={screen.title} recording={recording} />;
}

function Replay({ title, recording }: { title: string; recording: Recording }) {
  useDocumentTitle(title);
  const replay = useReplay(recording);
  const state = stateAt(recording, replay.position);
  return (
    <div>
      <h1 className="mb-2">{title}</h1>
      <Badge tone="warning">Recorded simulation</Badge>
      <p className="mt-2 mb-4 text-secondary">
        Illustrative events, played from this page at their recorded pace. The controls move only
        the playback: they do not start, pause or change a run.
      </p>
      <RunSummary run={state.run} />
      <ReplayControls replay={replay} state={state} total={recording.events.length} />
      <TaskTimeline run={state.run} />
      <EventList state={state} />
    </div>
  );
}
