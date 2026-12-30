import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link } from "react-router";

import { useApi } from "../../api/ApiContext";
import { errorKind } from "../../api/errors";
import type { RunsApi } from "../../api/proposed/runs";
import type { RunStatus } from "../../api/proposed/worklist";
import { PERMISSIONS_PATH, ROUTING_PATH, RUN_PARAM } from "../../app/screens";
import { isDenied, QueryView } from "../../shared/QueryView";
import { isWorking } from "../../shared/runStatuses";
import { Badge } from "../../shared/ui/Badge";
import { inlineLink } from "../../shared/ui/inlineLink";
import { useDocumentTitle } from "../../shared/useDocumentTitle";
import { CancelRun } from "./CancelRun";
import { EventList } from "./EventList";
import type { Connection } from "./followRun";
import { pollingInterval, runQuery } from "./runQueries";
import { RunSummary } from "./RunSummary";
import { TaskTimeline } from "./TaskTimeline";
import { useRunStream } from "./useRunStream";

interface RunDetailsProps {
  api: RunsApi;
  title: string;
  runId: string;
}

export function RunDetails({ api, title, runId }: RunDetailsProps) {
  useDocumentTitle(title);
  const { permissions, usage, workspaceId } = useApi();
  const [connection, setConnection] = useState<Connection>("connecting");
  const query = useQuery(runQuery(api, workspaceId, runId, connection === "live"));
  const isOffline = query.fetchStatus === "paused" && query.data !== undefined;
  const heading = useRef<HTMLHeadingElement>(null);
  const hasAccess = !query.error || !isDenied(errorKind(query.error));
  // A person may take days to review, so only a working run keeps a connection open.
  const canFollow = hasAccess && query.data !== undefined && isWorking(query.data.run.status);
  useRunStream(api, runId, canFollow, setConnection);
  return (
    <div>
      <h1 ref={heading} tabIndex={-1} className="mb-2 outline-none">
        {title}
      </h1>
      <p className="mb-4 text-secondary">
        Illustrative run and events. The API does not provide them yet.
      </p>
      {/* Outside the query view, so a failed update keeps its dialog and its key. */}
      {query.data && hasAccess && (
        <CancelRun api={api} run={query.data.run} fallbackFocus={heading} />
      )}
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
              <p className="mb-6 text-secondary">{describeUpdates(state.run.status, connection)}</p>
            )}
            <div className="mb-6 flex flex-wrap gap-x-6 empty:hidden">
              {usage && (
                <RunLink path={ROUTING_PATH} runId={runId}>
                  Cost of this run
                </RunLink>
              )}
              {permissions && (
                <RunLink path={PERMISSIONS_PATH} runId={runId}>
                  Permissions of this run
                </RunLink>
              )}
            </div>
            <TaskTimeline run={state.run} />
            <EventList state={state} />
          </>
        )}
      </QueryView>
    </div>
  );
}

function RunLink({ path, runId, children }: { path: string; runId: string; children: string }) {
  const search = new URLSearchParams({ [RUN_PARAM]: runId }).toString();
  return (
    <Link to={{ pathname: path, search }} className={inlineLink}>
      {children}
    </Link>
  );
}

function describeUpdates(status: RunStatus, connection: Connection): string {
  const interval = pollingInterval(status);
  if (interval === false) return "This run has ended, so the page no longer checks for updates.";
  if (isWorking(status) && connection === "live") return "Updates appear here as they happen.";
  const polling = `The page checks for updates every ${String(interval / 1000)} seconds.`;
  return isWorking(status) && connection === "lost"
    ? `Live updates stopped and will be tried again. ${polling}`
    : polling;
}
