import { useEffect, useState } from "react";

import type { Recording } from "../../api/proposed/runEvents";
import { delayToNext } from "./replay";

/** Moves a position over the recording. It changes nothing else, here or on a server. */
export function useReplay(recording: Recording) {
  const [position, setPosition] = useState(0);
  const [wantsToPlay, setWantsToPlay] = useState(false);
  const isAtEnd = position >= recording.events.length;
  const isPlaying = wantsToPlay && !isAtEnd;

  useEffect(() => {
    if (!isPlaying) return;
    const timer = setTimeout(
      () => {
        setPosition(position + 1);
      },
      delayToNext(recording, position),
    );
    return () => {
      clearTimeout(timer);
    };
  }, [isPlaying, position, recording]);

  return {
    position,
    isPlaying,
    isAtEnd,
    play: () => {
      if (!isAtEnd) setWantsToPlay(true);
    },
    pause: () => {
      setWantsToPlay(false);
    },
    step: () => {
      setWantsToPlay(false);
      if (!isAtEnd) setPosition(position + 1);
    },
    reset: () => {
      setWantsToPlay(false);
      setPosition(0);
    },
  };
}
