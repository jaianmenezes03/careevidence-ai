import type { RunSnapshot, RunTask, TaskAttempt } from "../../api/proposed/runEvents";
import { pollingInterval } from "./runQueries";

export interface TaskNode {
  task: RunTask;
  children: TaskNode[];
}

/** A task whose parent is missing, or that is its own ancestor, goes to the top, never away. */
export function buildTree(tasks: RunTask[]): TaskNode[] {
  const placed = new Set<string>();
  const toNode = (task: RunTask): TaskNode => {
    placed.add(task.task_id);
    const children = tasks.filter(
      (other) => other.parent_task_id === task.task_id && !placed.has(other.task_id),
    );
    return { task, children: children.map(toNode) };
  };
  const ids = new Set(tasks.map((task) => task.task_id));
  const roots = tasks
    .filter((task) => task.parent_task_id === null || !ids.has(task.parent_task_id))
    .map(toNode);
  for (const task of tasks) if (!placed.has(task.task_id)) roots.push(toNode(task));
  return roots;
}

export interface Span {
  task: RunTask;
  attempt: TaskAttempt;
  /** Milliseconds from the first start of the run. */
  start: number;
  /**
   * - ended: "end" is the recorded one
   * - open: still running, and "end" is the time of the last known state
   * - unknown: nobody recorded the end, so there is no "end"
   */
  kind: "ended" | "open" | "unknown";
  end: number | null;
}

export interface Timeline {
  /** By start, then by the order of the tasks. */
  spans: Span[];
  /** From the first start to the last known time, in milliseconds. */
  length: number;
}

/** Uses only times of the server. Nothing here reads the clock of the browser. */
export function buildTimeline(run: RunSnapshot): Timeline {
  const attempts = run.tasks.flatMap((task) => task.attempts.map((attempt) => ({ task, attempt })));
  if (attempts.length === 0) return { spans: [], length: 0 };
  const origin = Math.min(...attempts.map(({ attempt }) => Date.parse(attempt.started_at)));
  const hasEnded = pollingInterval(run.status) === false;
  const spans = attempts
    .map(({ task, attempt }): Span => {
      const start = Date.parse(attempt.started_at) - origin;
      // A run that has ended runs nothing, so an open attempt only lost its end.
      const isOpen = attempt.outcome === null && !hasEnded;
      const until = isOpen ? run.observed_at : attempt.ended_at;
      const end = until === null ? null : Date.parse(until) - origin;
      // An end before its start is a clock error, not a duration.
      if (end === null || end < start) return { task, attempt, start, kind: "unknown", end: null };
      return { task, attempt, start, kind: isOpen ? "open" : "ended", end };
    })
    .sort((a, b) => a.start - b.start);
  return { spans, length: Math.max(...spans.map(({ start, end }) => end ?? start)) };
}

/** Round steps of 1, 2 or 5, with at most six marks, from zero. */
export function ticks(length: number): number[] {
  if (length <= 0) return [0];
  const power = 10 ** Math.floor(Math.log10(length / 5));
  const step = [1, 2, 5, 10].map((factor) => factor * power).find((s) => length / s <= 5) ?? length;
  return Array.from({ length: Math.floor(length / step) + 1 }, (_, index) => index * step);
}

const seconds = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });

/** "1.5 s", "2 min 5 s" or "3 h 0 min". */
export function formatDuration(milliseconds: number): string {
  if (milliseconds < 60_000) return `${seconds.format(milliseconds / 1000)} s`;
  const total = Math.floor(milliseconds / 1000);
  const minutes = Math.floor(total / 60);
  return minutes < 60
    ? `${String(minutes)} min ${String(total % 60)} s`
    : `${String(Math.floor(minutes / 60))} h ${String(minutes % 60)} min`;
}
