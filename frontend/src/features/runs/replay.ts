import type { Recording } from "../../api/proposed/runEvents";
import { createRunState, receiveEvent, type RunState } from "./runState";

/** The run after its first "position" events, by the same rules as a live run. */
export const stateAt = ({ start, events }: Recording, position: number): RunState =>
  events.slice(0, position).reduce(receiveEvent, createRunState(start));

/** Milliseconds from the event at "position" to the next one, in the times of the recording. */
export function delayToNext({ start, events }: Recording, position: number): number {
  const next = events[position];
  if (!next) return 0;
  const current = events[position - 1]?.occurred_at ?? start.observed_at;
  return Math.max(0, Date.parse(next.occurred_at) - Date.parse(current));
}
