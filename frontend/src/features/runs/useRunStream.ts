import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { useApi } from "../../api/ApiContext";
import { errorKind } from "../../api/errors";
import { parseRunEvent } from "../../api/proposed/runEvents";
import type { RunsApi } from "../../api/proposed/runs";
import { isDenied } from "../../shared/QueryView";
import { type Connection, followRun } from "./followRun";
import { runKey } from "./runQueries";
import { receiveEvent, type RunState } from "./runState";

/** Puts the events of the run in its query as they happen, while "enabled". */
export function useRunStream(
  api: RunsApi,
  runId: string,
  enabled: boolean,
  onConnection: (connection: Connection) => void,
): void {
  const { workspaceId } = useApi();
  const client = useQueryClient();

  useEffect(() => {
    if (!enabled) return;
    const queryKey = runKey(workspaceId, runId);
    const leaving = new AbortController();
    const read = () => client.getQueryData<RunState>(queryKey);
    void followRun({
      signal: leaving.signal,
      connect: (after, handlers, signal) => api.stream(runId, after, handlers, signal),
      lastSequence: () => read()?.run.last_sequence ?? 0,
      receive: (raw) => {
        const error = client.getQueryState(queryKey)?.error;
        // A late event must not bring back a run that the person can no longer see.
        if (error && isDenied(errorKind(error))) return true;
        const state = read();
        if (!state) return false;
        const next = receiveEvent(state, parseRunEvent(raw));
        if (next !== state) client.setQueryData(queryKey, next);
        // The stream is in order, so a hole is a lost event and not a late one.
        return next.needsSnapshot === null && next.pending.length === 0;
      },
      recover: () => client.invalidateQueries({ queryKey }),
      onConnection: (next) => {
        if (!leaving.signal.aborted) onConnection(next);
      },
    });
    return () => {
      leaving.abort();
      onConnection("connecting");
    };
  }, [api, client, enabled, onConnection, runId, workspaceId]);
}
