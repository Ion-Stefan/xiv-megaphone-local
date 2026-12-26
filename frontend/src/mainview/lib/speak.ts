import { useCallback, useEffect, useRef, useState } from "react";
import type { StreamPlayback } from "../audio/stream-player";
import { stopTestLine } from "../audio/test-voice";

/**
 * For buttons that speak something on request. One thing plays at a time; pressing the
 * button of what is playing stops it. `playing` is the key of what is being spoken.
 */
export function useSpeak() {
  const [playing, setPlaying] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const current = useRef<string | null>(null);

  useEffect(
    () => () => {
      if (current.current !== null) stopTestLine();
    },
    [],
  );

  const stop = useCallback(() => {
    stopTestLine();
    current.current = null;
    setPlaying(null);
  }, []);

  const speak = useCallback(
    (key: string, start: () => StreamPlayback | null) => {
      if (current.current === key) {
        stop();
        return;
      }
      const playback = start();
      if (!playback) return;
      setError(null);
      current.current = key;
      setPlaying(key);
      playback.finished.then((result) => {
        if (current.current === key) {
          current.current = null;
          setPlaying(null);
        }
        if (result.kind === "errored") setError(result.error.message);
      });
    },
    [stop],
  );

  return { playing, error, speak, stop };
}
