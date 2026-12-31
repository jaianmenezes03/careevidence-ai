import { parseRunEvent, type RunSnapshot } from "../../api/proposed/runEvents";
import type { RunsApi } from "../../api/proposed/runs";
import { createRunState, receiveEvent, receiveSnapshot, type RunState } from "./runState";

/** The run as it was before its first event, to apply all of them from the start. */
const beforeFirstEvent = (run: RunSnapshot): RunSnapshot => ({
  ...run,
  status: "QUEUED",
  cancel_requested: false,
  draft_revision: 0,
  tasks: [],
  last_sequence: 0,
  observed_at: new Date(0).toISOString(),
});

/**
 * Adds what the stream brought to the newer state "current" while "loaded" was on its way, so a
 * slow answer never takes the screen back in time.
 */
export function addLaterEvents(loaded: RunState, current: RunState | undefined): RunState {
  const later = [...(current?.events ?? []), ...(current?.pending ?? [])].filter(
    (event) => event.sequence > loaded.run.last_sequence,
  );
  return later.reduce(receiveEvent, loaded);
}

/**
 * One round of polling. The state comes first and the events after it, so the events are never
 * older than the state. The state is applied last: it settles a gap or an event that this version
 * cannot read, without asking again.
 */
export async function loadRun(
  api: Pick<RunsApi, "get" | "getEvents">,
  runId: string,
  previous?: RunState,
  signal?: AbortSignal,
): Promise<RunState> {
  const snapshot = await api.get(runId, signal);
  let state = previous ?? createRunState(beforeFirstEvent(snapshot));
  let hasMore = snapshot.last_sequence > state.run.last_sequence;
  while (hasMore) {
    const after = state.run.last_sequence;
    const page = await api.getEvents(runId, after, signal);
    state = page.items.map(parseRunEvent).reduce(receiveEvent, state);
    // Without progress there is a gap or a bad event, and the next page would not help.
    hasMore = page.has_more && !state.needsSnapshot && state.run.last_sequence > after;
  }
  return receiveSnapshot(state, snapshot);
}
