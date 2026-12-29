import type { TaskAttempt } from "../../api/proposed/runEvents";
import { cn } from "../../shared/ui/cn";
import { formatDuration, type Span, ticks } from "./timeline";

const colors: Record<NonNullable<TaskAttempt["outcome"]>, string> = {
  SUCCEEDED: "bg-success",
  FAILED: "bg-danger",
  CANCELLED: "bg-secondary",
  INTERRUPTED: "",
};

const percent = (value: number, length: number) =>
  `${String(length > 0 ? (value / length) * 100 : 0)}%`;

/** A picture only. The table of attempts has the same times as text. */
export function TaskLane({ spans, length }: { spans: Span[]; length: number }) {
  return (
    <div aria-hidden className="relative mr-2 h-4 min-w-0">
      {spans.map(({ task, attempt, start, end, kind }) => (
        <span
          key={attempt.attempt}
          data-testid={`span-${task.task_id}-${String(attempt.attempt)}`}
          data-kind={kind}
          className={cn(
            "absolute inset-y-0 min-w-1 rounded-[3px]",
            attempt.outcome && colors[attempt.outcome],
            // No right border: it goes on.
            kind === "open" && "border-2 border-r-0 border-info bg-info-bg",
            // Only a mark at the start, because the length is not known.
            kind === "unknown" && "w-2 border-2 border-dashed border-warning bg-warning-bg",
          )}
          style={{
            left: percent(start, length),
            ...(end !== null && { width: percent(end - start, length) }),
          }}
        />
      ))}
    </div>
  );
}

export function TimeScale({ length, className }: { length: number; className?: string }) {
  return (
    <div aria-hidden className={cn("relative mr-2 h-5 text-[12px] text-secondary", className)}>
      {ticks(length).map((time) => (
        <span
          key={time}
          className={cn(
            "absolute whitespace-nowrap tabular-nums",
            // The last mark stays inside the page.
            time > length * 0.9 ? "-translate-x-full" : time > 0 && "-translate-x-1/2",
          )}
          style={{ left: percent(time, length) }}
        >
          {formatDuration(time)}
        </span>
      ))}
    </div>
  );
}
