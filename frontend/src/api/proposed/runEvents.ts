import { z } from "../zod";
import { runStatusSchema } from "./worklist";

// The state of a run (GAP-14, GAP-42) and its events (GAP-40). Events carry status only: no
// prompt, model text or quote. The names say "task" and never name a part of the engine (ADR-026).
// Polling and SSE must send the same events, so nothing here knows how they arrive.

const SUPPORTED_VERSION = /^1\.\d+$/;

const timestampSchema = z.iso.datetime({ offset: true });
const versionSchema = z.string().regex(SUPPORTED_VERSION);
const sequenceSchema = z.int().positive();
const attemptNumberSchema = z.int().positive();
/** A code from the server, never an error message. */
const reasonSchema = z.string().nullable();

const attemptSchema = z.object({
  attempt: attemptNumberSchema,
  started_at: timestampSchema,
  /** Null while it runs, and for an interrupted attempt, whose end nobody recorded. */
  ended_at: timestampSchema.nullable(),
  outcome: z.enum(["SUCCEEDED", "FAILED", "CANCELLED", "INTERRUPTED"]).nullable(),
  reason_code: reasonSchema,
});

const taskSchema = z.object({
  task_id: z.string(),
  parent_task_id: z.string().nullable(),
  /** What the task does, such as "retrieval". */
  role: z.string(),
  status: z.enum(["QUEUED", "RUNNING", "RETRYING", "SUCCEEDED", "FAILED", "SKIPPED", "CANCELLED"]),
  attempts: z.array(attemptSchema),
});

export const runSnapshotSchema = z.object({
  schema_version: versionSchema,
  run_id: z.string(),
  case_id: z.string(),
  status: runStatusSchema,
  cancel_requested: z.boolean(),
  /** Zero until there is a draft. */
  draft_revision: z.int().nonnegative(),
  tasks: z.array(taskSchema),
  /** The last event this state includes, or zero. */
  last_sequence: z.int().nonnegative(),
  /** Server time of this state. Open spans stop here when the connection is lost. */
  observed_at: timestampSchema,
});

const envelopeSchema = z.object({
  schema_version: versionSchema,
  run_id: z.string(),
  event_id: z.string(),
  /** Starts at 1 and grows by 1 in each run. */
  sequence: sequenceSchema,
  occurred_at: timestampSchema,
  type: z.string(),
});

const attemptRef = { task_id: z.string(), attempt: attemptNumberSchema };

const knownEventSchema = z.discriminatedUnion("type", [
  envelopeSchema.extend({
    type: z.literal("run.status_changed"),
    payload: z.object({ status: runStatusSchema }),
  }),
  envelopeSchema.extend({
    type: z.literal("run.cancel_requested"),
    payload: z.object({}),
  }),
  envelopeSchema.extend({
    type: z.literal("task.queued"),
    payload: taskSchema.pick({ task_id: true, parent_task_id: true, role: true }),
  }),
  envelopeSchema.extend({
    type: z.literal("task.started"),
    payload: z.object(attemptRef),
  }),
  envelopeSchema.extend({
    type: z.literal("task.retry_scheduled"),
    payload: z.object({ ...attemptRef, reason_code: reasonSchema }),
  }),
  envelopeSchema.extend({
    type: z.literal("task.finished"),
    payload: z.object({
      ...attemptRef,
      outcome: z.enum(["SUCCEEDED", "FAILED", "CANCELLED"]),
      reason_code: reasonSchema,
    }),
  }),
  envelopeSchema.extend({
    type: z.literal("task.skipped"),
    payload: z.object({ task_id: z.string(), reason_code: reasonSchema }),
  }),
  envelopeSchema.extend({
    type: z.literal("source.retrieved"),
    payload: z.object({ evidence_id: z.string() }),
  }),
  envelopeSchema.extend({
    type: z.literal("requirement.status_changed"),
    payload: z.object({
      requirement_id: z.string(),
      status: z.enum(["PRESENT", "MISSING", "CONTRADICTORY", "UNVERIFIED"]),
      evidence_ids: z.array(z.string()),
    }),
  }),
  envelopeSchema.extend({
    type: z.literal("draft.revision_created"),
    payload: z.object({ draft_revision: z.int().positive() }),
  }),
]);

const knownTypes = new Set<string>(
  knownEventSchema.options.map((option) => option.shape.type.value),
);

export type RunSnapshot = z.infer<typeof runSnapshotSchema>;
export type RunTask = z.infer<typeof taskSchema>;
export type TaskAttempt = z.infer<typeof attemptSchema>;
export type KnownRunEvent = z.infer<typeof knownEventSchema>;
/** An event added in a later 1.x version. It keeps its place in the sequence and shows nothing. */
export interface UnknownRunEvent extends Omit<z.infer<typeof envelopeSchema>, "type"> {
  type: "unknown";
}
export type RunEvent = KnownRunEvent | UnknownRunEvent;

/** A run that has already happened, kept with the page. */
export interface Recording {
  /** The run before its first event. */
  start: RunSnapshot;
  /** In order, without holes. */
  events: RunEvent[];
}

/** Returns null for an event this version cannot apply. The run then needs a new snapshot. */
export function parseRunEvent(raw: unknown): RunEvent | null {
  const envelope = envelopeSchema.safeParse(raw);
  if (!envelope.success) return null;
  if (!knownTypes.has(envelope.data.type)) return { ...envelope.data, type: "unknown" };
  return knownEventSchema.safeParse(raw).data ?? null;
}
