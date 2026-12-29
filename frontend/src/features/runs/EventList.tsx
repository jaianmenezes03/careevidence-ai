import { useSearchParams } from "react-router";

import { Timestamp } from "../../shared/ui/Timestamp";
import { EventDescription } from "./EventDescription";
import { eventGroups, EVENTS_PARAM, groupOf, readGroup } from "./eventFilter";
import type { RunState } from "./runState";

export function EventList({ state }: { state: RunState }) {
  const [params, setParams] = useSearchParams();
  const group = readGroup(params);
  const known = state.events.filter((event) => event.type !== "unknown");
  const visible = known.filter((event) => !group || groupOf(event) === group);
  const unknown = state.events.length - known.length;
  // A source that no requirement cites is not in the draft, so it has nothing to open.
  const cited = new Set(
    known.flatMap((event) =>
      event.type === "requirement.status_changed" ? event.payload.evidence_ids : [],
    ),
  );
  return (
    <section aria-labelledby="events">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
        <h2 id="events">Events</h2>
        <label className="flex flex-wrap items-center gap-x-3 gap-y-1 text-secondary">
          Show
          <select
            value={group ?? ""}
            onChange={({ target: { value } }) => {
              setParams(
                (current) => {
                  if (value) current.set(EVENTS_PARAM, value);
                  else current.delete(EVENTS_PARAM);
                  return current;
                },
                { preventScrollReset: true, replace: true },
              );
            }}
            className="min-h-9 max-w-full rounded-sm border border-control bg-surface px-3 text-text pointer-coarse:min-h-11"
          >
            <option value="">All events</option>
            {Object.entries(eventGroups).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      {!state.hasAllEvents && (
        <p className="mb-3">Some events of this run are missing here. Its status is complete.</p>
      )}
      {unknown > 0 && (
        <p className="mb-3">
          Events of a newer version, which this page cannot show: {String(unknown)}
        </p>
      )}
      <p className="mb-2 text-secondary">
        {visible.length} of {known.length} events, the oldest first
      </p>
      {visible.length > 0 && (
        <ol aria-labelledby="events" className="border-t border-line">
          {visible.map((event) => (
            <li
              key={event.event_id}
              className="grid gap-x-6 gap-y-1 border-b border-line py-3 compact:grid-cols-[260px_minmax(0,1fr)]"
            >
              <span className="text-secondary tabular-nums">
                <Timestamp value={event.occurred_at} precise />
              </span>
              <div className="min-w-0 break-words">
                <EventDescription event={event} run={state.run} cited={cited} />
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
