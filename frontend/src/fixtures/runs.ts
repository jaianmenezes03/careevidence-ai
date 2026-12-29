import { http, HttpResponse } from "msw";

import type { RunAccepted } from "../api/cases";
import type { Draft } from "../api/proposed/drafts";
import { type KnownRunEvent, parseRunEvent, type RunSnapshot } from "../api/proposed/runEvents";
import type { RunEventPage } from "../api/proposed/runs";
import { createRunState, receiveEvent } from "../features/runs/runState";
import { problem } from "./handlers";
import { recordedEvents, recordedStart } from "./runEvents";

const PAGE_SIZE = 20;

/** A run of case 03 that stopped during its second attempt to retrieve. */
export const RUNNING_RUN_ID = "run_syn_fixture_case_03";
const RUNNING_EVENTS = 15;

interface Entry {
  start: RunSnapshot;
  events: unknown[];
}

/** The rules proposed to the backend for the state and the events of a run. */
export function createRunFixtures() {
  const running = { run_id: RUNNING_RUN_ID, case_id: "case_syn_fixture_03" };
  const runs = new Map<string, Entry>([
    [recordedStart.run_id, { start: recordedStart, events: [...recordedEvents] }],
    [
      RUNNING_RUN_ID,
      {
        start: { ...recordedStart, ...running },
        events: recordedEvents
          .slice(0, RUNNING_EVENTS)
          .map((event) => ({ ...(event as KnownRunEvent), run_id: RUNNING_RUN_ID })),
      },
    ],
  ]);
  const stateOf = ({ start, events }: Entry) =>
    events.map(parseRunEvent).reduce(receiveEvent, createRunState(start)).run;
  const add = (entry: Entry, change: Pick<KnownRunEvent, "type" | "payload">) => {
    const sequence = entry.events.length + 1;
    entry.events.push({
      schema_version: "1.0",
      run_id: entry.start.run_id,
      event_id: `evt_syn_fixture_added_${String(sequence)}`,
      sequence,
      occurred_at: new Date().toISOString(),
      ...change,
    });
  };
  const notFound = () => problem(404, "Not Found", "Run not found.");

  return {
    /** Stays queued, as in the inbox: nothing executes a run in the fixture build. */
    accept: (run: RunAccepted) => {
      const { run_id, case_id } = run;
      const start = { ...recordedStart, run_id, case_id, observed_at: new Date().toISOString() };
      runs.set(run_id, { start, events: [] });
    },
    /** Keeps the run in agreement with a decision about its draft. */
    updateDraft: ({ run_id, status, draft_revision }: Draft) => {
      const entry = runs.get(run_id);
      if (!entry) return;
      const run = stateOf(entry);
      if (run.draft_revision !== draft_revision) {
        add(entry, { type: "draft.revision_created", payload: { draft_revision } });
      }
      if (run.status !== status) add(entry, { type: "run.status_changed", payload: { status } });
    },
    handlers: [
      http.get("*/v1/runs/:runId", ({ params }) => {
        const entry = runs.get(String(params.runId));
        return entry ? HttpResponse.json(stateOf(entry)) : notFound();
      }),
      http.get("*/v1/runs/:runId/events", ({ params, request }) => {
        const entry = runs.get(String(params.runId));
        if (!entry) return notFound();
        const after = Number(new URL(request.url).searchParams.get("after"));
        const body: RunEventPage = {
          items: entry.events.slice(after, after + PAGE_SIZE),
          has_more: entry.events.length > after + PAGE_SIZE,
        };
        return HttpResponse.json(body);
      }),
    ],
  };
}
