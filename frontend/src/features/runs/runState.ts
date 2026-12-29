import type {
  KnownRunEvent,
  RunEvent,
  RunSnapshot,
  RunTask,
  TaskAttempt,
} from "../../api/proposed/runEvents";

/** Early events kept while an older one is missing. More than this needs a snapshot. */
export const MAX_PENDING = 200;

/**
 * Why the events alone can no longer give the state of the run.
 * - incompatible: an event this version cannot read, or one of another run
 * - inconsistent: an event about a task or attempt that does not exist here
 * - overflow: too many events arrived after a missing one
 */
export type SnapshotReason = "incompatible" | "inconsistent" | "overflow";

export interface RunState {
  /** The state of the run after its event number "last_sequence". */
  run: RunSnapshot;
  /** Applied events, in order. */
  events: RunEvent[];
  /** False when the server gave a state without all the events that led to it. */
  hasAllEvents: boolean;
  /** Events after a missing one, in order. Not empty means that there is a gap. */
  pending: RunEvent[];
  /** Not null stops every update until a new snapshot arrives. */
  needsSnapshot: SnapshotReason | null;
}

export function createRunState(run: RunSnapshot): RunState {
  return {
    run,
    events: [],
    hasAllEvents: run.last_sequence === 0,
    pending: [],
    needsSnapshot: null,
  };
}

/** Takes one event in any order, once or repeated. Null is an event that could not be read. */
export function receiveEvent(state: RunState, event: RunEvent | null): RunState {
  if (state.needsSnapshot) return state;
  if (event?.run_id !== state.run.run_id) return { ...state, needsSnapshot: "incompatible" };
  if (event.sequence <= state.run.last_sequence) return state;
  if (state.pending.some((other) => other.sequence === event.sequence)) return state;
  const pending = [...state.pending, event].sort((a, b) => a.sequence - b.sequence);
  const next = applyPending({ ...state, pending });
  return next.pending.length > MAX_PENDING ? { ...next, needsSnapshot: "overflow" } : next;
}

/** Takes the state from the server, which wins over the events. An older one is a late answer. */
export function receiveSnapshot(state: RunState, run: RunSnapshot): RunState {
  if (run.run_id !== state.run.run_id) throw new Error("Snapshot of another run");
  if (run.last_sequence < state.run.last_sequence) return state;
  return applyPending({
    ...state,
    run,
    hasAllEvents: state.hasAllEvents && run.last_sequence === state.run.last_sequence,
    pending: state.pending.filter((event) => event.sequence > run.last_sequence),
    needsSnapshot: null,
  });
}

function applyPending(state: RunState): RunState {
  let { run } = state;
  const events = [...state.events];
  const pending = [...state.pending];
  let needsSnapshot = state.needsSnapshot;
  for (let next = pending[0]; next?.sequence === run.last_sequence + 1; next = pending[0]) {
    const { event_id } = next;
    // The same event sent again with a new number only moves the sequence.
    const isRepeated = events.some((event) => event.event_id === event_id);
    const changed = isRepeated || next.type === "unknown" ? run : applyEvent(run, next);
    if (!changed) {
      needsSnapshot = "inconsistent";
      break;
    }
    run = {
      ...changed,
      last_sequence: next.sequence,
      observed_at: latest(run.observed_at, next.occurred_at),
    };
    if (!isRepeated) events.push(next);
    pending.shift();
  }
  return { ...state, run, events, pending, needsSnapshot };
}

/** Returns null when the event does not fit the state. */
function applyEvent(run: RunSnapshot, event: KnownRunEvent): RunSnapshot | null {
  switch (event.type) {
    case "run.status_changed":
      return { ...run, status: event.payload.status };
    case "run.cancel_requested":
      return { ...run, cancel_requested: true };
    case "draft.revision_created":
      return { ...run, draft_revision: event.payload.draft_revision };
    case "source.retrieved":
    case "requirement.status_changed":
      // Shown in the list of events only. The draft has the current status of each requirement.
      return run;
    case "task.queued": {
      const { task_id, parent_task_id } = event.payload;
      const has = (id: string) => run.tasks.some((task) => task.task_id === id);
      if (has(task_id) || (parent_task_id !== null && !has(parent_task_id))) return null;
      return {
        ...run,
        tasks: [...run.tasks, { ...event.payload, status: "QUEUED", attempts: [] }],
      };
    }
    case "task.started":
      return changeTask(run, event.payload.task_id, (task) =>
        startAttempt(task, event.payload.attempt, event.occurred_at),
      );
    case "task.retry_scheduled": {
      const { task_id, attempt, reason_code } = event.payload;
      return changeTask(run, task_id, (task) =>
        endAttempt(task, attempt, "RETRYING", {
          ended_at: event.occurred_at,
          outcome: "FAILED",
          reason_code,
        }),
      );
    }
    case "task.finished": {
      const { task_id, attempt, outcome, reason_code } = event.payload;
      return changeTask(run, task_id, (task) =>
        endAttempt(task, attempt, outcome, { ended_at: event.occurred_at, outcome, reason_code }),
      );
    }
    case "task.skipped":
      return changeTask(run, event.payload.task_id, (task) =>
        task.status === "QUEUED" ? { ...task, status: "SKIPPED" } : null,
      );
  }
}

function changeTask(
  run: RunSnapshot,
  taskId: string,
  change: (task: RunTask) => RunTask | null,
): RunSnapshot | null {
  const task = run.tasks.find((candidate) => candidate.task_id === taskId);
  const changed = task && change(task);
  if (!changed) return null;
  return { ...run, tasks: run.tasks.map((other) => (other === task ? changed : other)) };
}

function startAttempt(task: RunTask, attempt: number, startedAt: string): RunTask | null {
  if (!["QUEUED", "RUNNING", "RETRYING"].includes(task.status)) return null;
  if (attempt <= (task.attempts.at(-1)?.attempt ?? 0)) return null;
  // A worker that died never says when its attempt ended.
  const earlier = task.attempts.map((other): TaskAttempt =>
    other.outcome === null ? { ...other, outcome: "INTERRUPTED" } : other,
  );
  const started: TaskAttempt = {
    attempt,
    started_at: startedAt,
    ended_at: null,
    outcome: null,
    reason_code: null,
  };
  return { ...task, status: "RUNNING", attempts: [...earlier, started] };
}

function endAttempt(
  task: RunTask,
  attempt: number,
  status: RunTask["status"],
  end: Pick<TaskAttempt, "ended_at" | "outcome" | "reason_code">,
): RunTask | null {
  const current = task.attempts.at(-1);
  if (current?.attempt !== attempt || current.outcome !== null) return null;
  return { ...task, status, attempts: [...task.attempts.slice(0, -1), { ...current, ...end }] };
}

/** Compared as times, because two valid texts of the same time can differ. */
const latest = (a: string, b: string) => (Date.parse(b) > Date.parse(a) ? b : a);
