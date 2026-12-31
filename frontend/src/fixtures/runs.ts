import { http, HttpResponse } from "msw";

import type { RunAccepted } from "../api/cases";
import type { Draft } from "../api/proposed/drafts";
import { parseRunEvent, type RunSnapshot } from "../api/proposed/runEvents";
import type { CancelAccepted, RunEventPage } from "../api/proposed/runs";
import type { RunStatus } from "../api/cases";
import { createRunState, receiveEvent } from "../features/runs/runState";
import { hasEnded, isWorking } from "../shared/runStatuses";
import { auditPageOf } from "./audit";
import { addEvent, after, createCaseRuns, type RunEntry } from "./caseRuns";
import { problem } from "./handlers";
import { permissionsOf } from "./permissions";
import { recordedEvents, recordedStart } from "./runEvents";
import { streamEvents } from "./runStream";
import { usageOf } from "./usage";

const PAGE_SIZE = 20;

/** A run of case 03 that stopped during its second attempt to retrieve. */
export const RUNNING_RUN_ID = "run_syn_fixture_case_03";

interface Options {
  /** Called once for each run. Its worker would now look for a safe point to stop. */
  onCancelRequested?: (runId: string) => void;
  onCancelled?: (runId: string, status: RunStatus) => void;
}

/** The rules proposed to the backend for the state, the events and the cancellation of a run. */
export function createRunFixtures({ onCancelRequested, onCancelled }: Options = {}) {
  const runs = new Map<string, RunEntry>(
    [
      { start: recordedStart, events: [...recordedEvents], listeners: new Set<() => void>() },
      ...createCaseRuns(),
    ].map((entry) => [entry.start.run_id, entry]),
  );
  /** The run of each cancel request, by its key. */
  const cancelKeys = new Map<string, string>();
  const stateOf = ({ start, events }: RunEntry): RunSnapshot =>
    events.map(parseRunEvent).reduce(receiveEvent, createRunState(start)).run;
  const notFound = () => problem(404, "Not Found", "Run not found.");

  return {
    find: (runId: string) => runs.get(runId)?.start,
    /** Stays queued, as in the inbox: nothing executes a run in the fixture build. */
    accept: (run: RunAccepted) => {
      const { run_id, case_id } = run;
      const start = { ...recordedStart, run_id, case_id, observed_at: new Date().toISOString() };
      runs.set(run_id, { start, events: [], listeners: new Set() });
    },
    /** Keeps the run in agreement with a decision about its draft. */
    updateDraft: ({ run_id, status, draft_revision }: Draft) => {
      const entry = runs.get(run_id);
      if (!entry) return;
      const run = stateOf(entry);
      if (hasEnded(run.status)) return;
      const now = new Date().toISOString();
      if (run.draft_revision !== draft_revision) {
        addEvent(entry, now, { type: "draft.revision_created", payload: { draft_revision } });
      }
      if (run.status !== status) {
        addEvent(entry, now, { type: "run.status_changed", payload: { status } });
      }
    },
    isCancelled: (runId: string) => {
      const entry = runs.get(runId);
      return entry !== undefined && stateOf(entry).status === "CANCELLED";
    },
    /** What a worker does at its next safe point after a cancel request. */
    finishCancel: (runId: string) => {
      const entry = runs.get(runId);
      if (!entry) return;
      const run = stateOf(entry);
      if (!run.cancel_requested || !isWorking(run.status)) return;
      // From the time of the run, because the recorded runs are not of today.
      const now = after(run.observed_at, 3);
      // The children end before their parent.
      for (const { task_id, status, attempts } of [...run.tasks].reverse()) {
        const attempt = attempts.at(-1)?.attempt;
        if (status === "RUNNING" && attempt !== undefined) {
          addEvent(entry, now, {
            type: "task.finished",
            payload: { task_id, attempt, outcome: "CANCELLED", reason_code: "cancel_requested" },
          });
        } else if (status === "QUEUED") {
          addEvent(entry, now, {
            type: "task.skipped",
            payload: { task_id, reason_code: "cancel_requested" },
          });
        }
      }
      addEvent(entry, now, { type: "run.status_changed", payload: { status: "CANCELLED" } });
      onCancelled?.(runId, "CANCELLED");
    },
    handlers: [
      http.get("*/v1/runs/:runId", ({ params }) => {
        const entry = runs.get(String(params.runId));
        return entry ? HttpResponse.json(stateOf(entry)) : notFound();
      }),
      http.get("*/v1/runs/:runId/usage", ({ params }) => {
        const entry = runs.get(String(params.runId));
        return entry ? HttpResponse.json(usageOf(stateOf(entry))) : notFound();
      }),
      http.get("*/v1/runs/:runId/permissions", ({ params }) => {
        const entry = runs.get(String(params.runId));
        return entry ? HttpResponse.json(permissionsOf(stateOf(entry))) : notFound();
      }),
      http.get("*/v1/runs/:runId/audit-events", ({ params, request }) => {
        const entry = runs.get(String(params.runId));
        if (!entry) return notFound();
        return HttpResponse.json(auditPageOf(stateOf(entry), new URL(request.url).searchParams));
      }),
      http.get("*/v1/runs/:runId/events", ({ params, request }) => {
        const entry = runs.get(String(params.runId));
        if (!entry) return notFound();
        if (request.headers.get("Accept") === "text/event-stream") {
          const hasRunEnded = () => hasEnded(stateOf(entry).status);
          return streamEvents(entry, request, hasRunEnded);
        }
        const last = Number(new URL(request.url).searchParams.get("after"));
        const body: RunEventPage = {
          items: entry.events.slice(last, last + PAGE_SIZE),
          has_more: entry.events.length > last + PAGE_SIZE,
        };
        return HttpResponse.json(body);
      }),
      http.post("*/v1/runs/:runId/cancel", ({ params, request }) => {
        const runId = String(params.runId);
        const key = request.headers.get("Idempotency-Key")?.trim();
        if (!key) {
          return problem(422, "Unprocessable Entity", "Idempotency-Key header is required.");
        }
        const entry = runs.get(runId);
        if (!entry) return notFound();
        if ((cancelKeys.get(key) ?? runId) !== runId) {
          return problem(409, "Conflict", "Idempotency-Key already used with another run.");
        }
        const run = stateOf(entry);
        // A repeated request gets the same answer, whatever its key.
        if (!run.cancel_requested) {
          if (!isWorking(run.status)) {
            return problem(409, "Conflict", "The run is not queued or running.");
          }
          addEvent(entry, after(run.observed_at, 1), {
            type: "run.cancel_requested",
            payload: {},
          });
          onCancelRequested?.(runId);
        }
        cancelKeys.set(key, runId);
        const body: CancelAccepted = {
          run_id: runId,
          status: run.status,
          cancel_requested: true,
        };
        return HttpResponse.json(body, { status: 202 });
      }),
    ],
  };
}
