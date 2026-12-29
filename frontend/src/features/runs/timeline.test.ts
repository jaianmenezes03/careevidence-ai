// @vitest-environment node
import { expect, it } from "vitest";

import {
  parseRunEvent,
  type RunSnapshot,
  type RunTask,
  type TaskAttempt,
} from "../../api/proposed/runEvents";
import { recordedEvents, recordedStart } from "../../fixtures/runEvents";
import { createRunState, receiveEvent } from "./runState";
import { buildTimeline, buildTree, formatDuration, type TaskNode, ticks } from "./timeline";

const at = (second: number) => new Date(Date.UTC(2026, 0, 19, 10, 0, second)).toISOString();
const attempt = (
  number: number,
  start: number,
  end: number | null,
  outcome: TaskAttempt["outcome"],
): TaskAttempt => ({
  attempt: number,
  started_at: at(start),
  ended_at: end === null ? null : at(end),
  outcome,
  reason_code: null,
});
const task = (id: string, attempts: TaskAttempt[] = [], parent: string | null = null): RunTask => ({
  task_id: id,
  parent_task_id: parent,
  role: id,
  status: "RUNNING",
  attempts,
});
const run = (tasks: RunTask[], changes: Partial<RunSnapshot> = {}): RunSnapshot => ({
  ...recordedStart,
  status: "RUNNING",
  observed_at: at(20),
  tasks,
  ...changes,
});
const shape = (snapshot: RunSnapshot) =>
  buildTimeline(snapshot).spans.map(({ task: { task_id }, start, end, kind }) => [
    task_id,
    start,
    end,
    kind,
  ]);

it("puts overlapping tasks and both attempts of a retry on one scale", () => {
  const recorded = recordedEvents
    .map(parseRunEvent)
    .reduce(receiveEvent, createRunState(recordedStart)).run;
  expect(shape(recorded)).toEqual([
    ["run", 0, 6900, "ended"],
    ["context", 100, 1200, "ended"],
    ["policy", 1200, 2400, "ended"],
    ["retrieval", 2400, 3200, "ended"],
    ["retrieval", 4200, 5700, "ended"],
    ["verification", 5200, 6600, "ended"],
  ]);
  // Not until "observed_at": the wait for a person is not work.
  expect(buildTimeline({ ...recorded, observed_at: "2026-01-21T10:00:00Z" }).length).toBe(6900);
});

it("draws an open attempt until the last known state, and not after it", () => {
  const tasks = [task("a", [attempt(1, 10, null, null)])];
  expect(shape(run(tasks))).toEqual([["a", 0, 10_000, "open"]]);
  expect(shape(run(tasks, { observed_at: at(25) }))).toEqual([["a", 0, 15_000, "open"]]);
});

it.each(["FINALIZED", "REJECTED", "CANCELLED", "FAILED"] as const)(
  "does not know the end of an attempt left open by a run that is %s",
  (status) => {
    const tasks = [task("a", [attempt(1, 10, null, null)])];
    expect(shape(run(tasks, { status }))).toEqual([["a", 0, null, "unknown"]]);
  },
);

it("gives no length to an interrupted attempt or to an end before its start", () => {
  const tasks = [
    task("a", [attempt(1, 10, null, "INTERRUPTED"), attempt(2, 15, 18, "SUCCEEDED")]),
    task("b", [attempt(1, 16, 12, "FAILED")]),
  ];
  expect(shape(run(tasks))).toEqual([
    ["a", 0, null, "unknown"],
    ["a", 5000, 8000, "ended"],
    ["b", 6000, null, "unknown"],
  ]);
});

it("has nothing to draw before the first start", () => {
  expect(buildTimeline(run([task("a")]))).toEqual({ spans: [], length: 0 });
});

it("keeps every task in the tree, even with a missing parent or a cycle", () => {
  const ids = (nodes: TaskNode[]): unknown[] =>
    nodes.map((node) => [node.task.task_id, ids(node.children)]);
  const tasks = [
    task("root"),
    task("child", [], "root"),
    task("lost", [], "missing"),
    task("x", [], "y"),
    task("y", [], "x"),
  ];
  expect(ids(buildTree(tasks))).toEqual([
    ["root", [["child", []]]],
    ["lost", []],
    ["x", [["y", []]]],
  ]);
});

it.each([
  [0, [0]],
  [6900, [0, 2000, 4000, 6000]],
  [10_000, [0, 2000, 4000, 6000, 8000, 10_000]],
  [400, [0, 100, 200, 300, 400]],
])("marks a scale of %i ms at %j", (length, expected) => {
  expect(ticks(length)).toEqual(expected);
});

it.each([
  [0, "0 s"],
  [1500, "1.5 s"],
  [125_000, "2 min 5 s"],
  [10_800_000, "3 h 0 min"],
])("writes %i ms as %s", (value, expected) => {
  expect(formatDuration(value)).toBe(expected);
});
