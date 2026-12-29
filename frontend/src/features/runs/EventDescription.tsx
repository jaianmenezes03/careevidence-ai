import type { KnownRunEvent, RunSnapshot } from "../../api/proposed/runEvents";
import { requirementStatuses } from "../../shared/requirementStatuses";
import { RunStatusBadge } from "../../shared/RunStatusBadge";
import { Badge } from "../../shared/ui/Badge";
import { DraftLink } from "./DraftLink";

interface EventDescriptionProps {
  event: KnownRunEvent;
  run: RunSnapshot;
  /** Evidence that a requirement cites. */
  cited: Set<string>;
}

const outcomes = {
  SUCCEEDED: { label: "Succeeded", tone: "success" },
  FAILED: { label: "Failed", tone: "danger" },
  CANCELLED: { label: "Cancelled", tone: "neutral" },
} as const;

/** Only what the event says. Codes stay as the server sent them. */
export function EventDescription({ event, run, cited }: EventDescriptionProps) {
  const hasDraft = run.draft_revision > 0;
  switch (event.type) {
    case "run.status_changed":
      return (
        <p>
          Run status: <RunStatusBadge status={event.payload.status} />
        </p>
      );
    case "run.cancel_requested":
      return <p>Someone asked to cancel the run</p>;
    case "draft.revision_created":
      return <p>Draft revision {event.payload.draft_revision} created</p>;
    case "task.queued":
      return <p>Task {event.payload.role} queued</p>;
    case "task.started":
      return (
        <p>
          Task {roleOf(run, event.payload.task_id)} started, attempt {event.payload.attempt}
        </p>
      );
    case "task.retry_scheduled":
      return (
        <p>
          Task {roleOf(run, event.payload.task_id)} failed on attempt {event.payload.attempt} and
          will try again
          <Reason code={event.payload.reason_code} />
        </p>
      );
    case "task.finished": {
      const { label, tone } = outcomes[event.payload.outcome];
      return (
        <p>
          Task {roleOf(run, event.payload.task_id)} ended on attempt {event.payload.attempt}:{" "}
          <Badge tone={tone}>{label}</Badge>
          <Reason code={event.payload.reason_code} />
        </p>
      );
    }
    case "task.skipped":
      return (
        <p>
          Task {roleOf(run, event.payload.task_id)} skipped
          <Reason code={event.payload.reason_code} />
        </p>
      );
    case "source.retrieved": {
      const { evidence_id: id } = event.payload;
      return (
        <p>
          Source retrieved:{" "}
          {hasDraft && cited.has(id) ? (
            <DraftLink run={run} evidenceId={id}>
              {id}
            </DraftLink>
          ) : (
            <span className="break-all">{id}</span>
          )}
        </p>
      );
    }
    case "requirement.status_changed": {
      const { requirement_id: id, status } = event.payload;
      const { label, tone } = requirementStatuses[status];
      return (
        <p>
          Requirement{" "}
          {hasDraft ? (
            <DraftLink run={run} requirementId={id}>
              {id}
            </DraftLink>
          ) : (
            id
          )}
          : <Badge tone={tone}>{label}</Badge>
        </p>
      );
    }
  }
}

const roleOf = (run: RunSnapshot, taskId: string) =>
  run.tasks.find((task) => task.task_id === taskId)?.role ?? taskId;

function Reason({ code }: { code: string | null }) {
  return code === null ? null : <span className="text-secondary"> ({code})</span>;
}
