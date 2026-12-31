import type { RunState } from "./runState";
import { Button } from "../../shared/ui/Button";
import { EventDescription } from "./EventDescription";
import type { useReplay } from "./useReplay";

interface ReplayControlsProps {
  replay: ReturnType<typeof useReplay>;
  state: RunState;
  total: number;
}

const noSources = new Set<string>();

/** The buttons use "aria-disabled", because "disabled" would drop the keyboard focus. */
export function ReplayControls({ replay, state, total }: ReplayControlsProps) {
  const { position, isPlaying, isAtEnd, play, pause, step, reset } = replay;
  const event = state.events.at(-1);
  return (
    <section aria-labelledby="replay" className="mb-8">
      <h2 id="replay" className="mb-3">
        Playback
      </h2>
      <div className="mb-3 flex flex-wrap gap-2">
        <Button variant="primary" aria-disabled={isAtEnd} onClick={isPlaying ? pause : play}>
          {isPlaying ? "Pause" : "Play"}
        </Button>
        <Button aria-disabled={isAtEnd} onClick={step}>
          Step
        </Button>
        <Button aria-disabled={position === 0} onClick={reset}>
          Reset
        </Button>
      </div>
      {/* Silent while it plays, when the events come faster than speech. */}
      <div aria-live={isPlaying ? "off" : "polite"} aria-atomic className="min-h-12">
        <p className="text-secondary tabular-nums">
          Event {position} of {total}
        </p>
        {event && event.type !== "unknown" ? (
          <EventDescription event={event} run={state.run} cited={noSources} />
        ) : (
          position === 0 && <p>Before the first event</p>
        )}
      </div>
    </section>
  );
}
