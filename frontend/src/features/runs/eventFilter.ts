import type { KnownRunEvent } from "../../api/proposed/runEvents";

export const EVENTS_PARAM = "events";

export const eventGroups = {
  run: "Run and draft",
  tasks: "Tasks",
  sources: "Sources",
  requirements: "Requirements",
} as const;

export type EventGroup = keyof typeof eventGroups;

const groupByType: Record<KnownRunEvent["type"], EventGroup> = {
  "run.status_changed": "run",
  "run.cancel_requested": "run",
  "draft.revision_created": "run",
  "task.queued": "tasks",
  "task.started": "tasks",
  "task.retry_scheduled": "tasks",
  "task.finished": "tasks",
  "task.skipped": "tasks",
  "source.retrieved": "sources",
  "requirement.status_changed": "requirements",
};

export const groupOf = (event: KnownRunEvent) => groupByType[event.type];

/** Undefined shows every event, also for a value in the address that is not a group. */
export function readGroup(params: URLSearchParams): EventGroup | undefined {
  const value = params.get(EVENTS_PARAM);
  return (Object.keys(eventGroups) as EventGroup[]).find((group) => group === value);
}
