import { cn } from "../../shared/ui/cn";
import { formatDuration, type Span, ticks } from "./timeline";

type Look = "succeeded" | "failed" | "cancelled" | "open" | "unknown";

const looks: Record<Look, { label: string; className: string }> = {
  succeeded: { label: "Succeeded", className: "bg-success" },
  failed: { label: "Failed", className: "bg-danger" },
  cancelled: { label: "Cancelled", className: "bg-secondary" },
  // No right border: it goes on.
  open: { label: "Running", className: "border-2 border-r-0 border-info bg-info-bg" },
  // Only a mark at the start, because the length is not known.
  unknown: {
    label: "End not recorded",
    className: "w-2 border-2 border-dashed border-warning bg-warning-bg",
  },
};

function lookOf({ kind, attempt }: Span): Look {
  if (kind !== "ended") return kind;
  switch (attempt.outcome) {
    case "SUCCEEDED":
      return "succeeded";
    case "FAILED":
      return "failed";
    case "CANCELLED":
      return "cancelled";
    default:
      return "unknown";
  }
}

const percent = (value: number, length: number) =>
  `${String(length > 0 ? (value / length) * 100 : 0)}%`;

/** A picture only. The table of attempts has the same times as text. */
export function TaskLane({ spans, length }: { spans: Span[]; length: number }) {
  return (
    <div aria-hidden className="relative mr-2 h-4 min-w-0">
      {spans.map((span) => (
        <span
          key={span.attempt.attempt}
          data-testid={`span-${span.task.task_id}-${String(span.attempt.attempt)}`}
          data-kind={span.kind}
          className={cn("absolute inset-y-0 min-w-1 rounded-[3px]", looks[lookOf(span)].className)}
          style={{
            left: percent(span.start, length),
            ...(span.end !== null && { width: percent(span.end - span.start, length) }),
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

/** What each kind of bar on the timeline means. */
export function LaneLegend({ spans }: { spans: Span[] }) {
  const used = new Set(spans.map(lookOf));
  return (
    <ul aria-hidden className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-secondary">
      {(Object.keys(looks) as Look[])
        .filter((look) => used.has(look))
        .map((look) => (
          <li key={look} className="flex items-center gap-2">
            <span className={cn("h-3 w-6 rounded-[3px]", looks[look].className)} />
            {looks[look].label}
          </li>
        ))}
    </ul>
  );
}
