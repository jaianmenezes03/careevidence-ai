import { useQuery } from "@tanstack/react-query";

import { useApi } from "../../api/ApiContext";
import type { RunsApi } from "../../api/proposed/runs";
import { QueryView } from "../../shared/QueryView";
import { Badge } from "../../shared/ui/Badge";
import { useDocumentTitle } from "../../shared/useDocumentTitle";
import { EventList } from "./EventList";
import { pollingInterval, runQuery } from "./runQueries";
import { RunSummary } from "./RunSummary";
import { TaskTimeline } from "./TaskTimeline";

interface RunDetailsProps {
  api: RunsApi;
  title: string;
  runId: string;
}

export function RunDetails({ api, title, runId }: RunDetailsProps) {
  useDocumentTitle(title);
  const { workspaceId } = useApi();
  const query = useQuery(runQuery(api, workspaceId, runId));
  const isOffline = query.fetchStatus === "paused" && query.data !== undefined;
  return (
    <div>
      <h1 className="mb-2">{title}</h1>
      <p className="mb-4 text-secondary">
        Illustrative run and events. The API does not provide them yet.
      </p>
      {isOffline && !query.error && (
        <div role="alert" className="mb-4 flex flex-col items-start gap-2">
          <Badge tone="warning">May be outdated</Badge>
          <p>You are offline. The run updates when the connection returns.</p>
        </div>
      )}
      <QueryView query={query} subject="run">
        {(state) => (
          <>
            <RunSummary run={state.run} />
            {!query.error && !isOffline && (
              <p className="mb-6 text-secondary">
                {describeUpdates(pollingInterval(state.run.status))}
              </p>
            )}
            <TaskTimeline run={state.run} />
            <EventList state={state} />
          </>
        )}
      </QueryView>
    </div>
  );
}

const describeUpdates = (interval: number | false) =>
  interval === false
    ? "This run has ended, so the page no longer checks for updates."
    : `The page checks for updates every ${String(interval / 1000)} seconds.`;
