import type { RunTask, TaskAttempt } from "../../api/proposed/runEvents";
import type { BadgeTone } from "../../shared/ui/Badge";

export const taskStatuses: Record<RunTask["status"], { label: string; tone: BadgeTone }> = {
  QUEUED: { label: "Queued", tone: "neutral" },
  RUNNING: { label: "Running", tone: "info" },
  RETRYING: { label: "Waiting to retry", tone: "warning" },
  SUCCEEDED: { label: "Succeeded", tone: "success" },
  FAILED: { label: "Failed", tone: "danger" },
  SKIPPED: { label: "Skipped", tone: "neutral" },
  CANCELLED: { label: "Cancelled", tone: "neutral" },
};

type Outcome = NonNullable<TaskAttempt["outcome"]>;

export const attemptOutcomes: Record<Outcome, { label: string; tone: BadgeTone }> = {
  SUCCEEDED: taskStatuses.SUCCEEDED,
  FAILED: taskStatuses.FAILED,
  CANCELLED: taskStatuses.CANCELLED,
  INTERRUPTED: { label: "Interrupted", tone: "warning" },
};
