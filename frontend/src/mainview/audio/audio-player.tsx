import { useEffect, useRef } from "react";
import { env } from "../../shared/env";
import { createStream, streamAudio } from "../api";
import { lineFromRequest } from "../lib/lines";
import { activePreset, useStore } from "../store";
import { AudioScheduler } from "./audio-scheduler";
import { StreamPlayer } from "./stream-player";
import { registerTestPlayer } from "./test-voice";

/** Sample rate the speech server produces; the output context is opened at it up front. */
const SPEECH_SAMPLE_RATE = 44100;

export function AudioPlayer() {
  const schedulerRef = useRef<AudioScheduler | null>(null);

  useEffect(() => {
    // One output context for the whole app, opened now rather than on the first
    // line, and left running so the audio device is already awake when speech arrives.
    let audioContext: AudioContext | null = null;
    const getAudioContext = (sampleRate: number) => {
      if (
        !audioContext ||
        audioContext.state === "closed" ||
        audioContext.sampleRate !== sampleRate
      ) {
        audioContext?.close().catch(() => {});
        audioContext = new AudioContext({ sampleRate, latencyHint: "interactive" });
      }
      return audioContext;
    };
    getAudioContext(SPEECH_SAMPLE_RATE);

    const makePlayer = () =>
      new StreamPlayer({
        createStream,
        streamAudio,
        getAudioContext,
        getSpeakingRate: () => activePreset(useStore.getState())?.speakingRate ?? 1,
        // The Home page shows which voice each line got.
        onAccepted: (jobId, stream) => useStore.getState().setLineVoice(jobId, stream.voice),
        getVolume: () => useStore.getState().volume,
        getMuted: () => useStore.getState().muted,
        subscribeAudioSettings: (listener) => useStore.subscribe(listener),
        // With VITE_DEBUG=true every line reports how long it took to become audible.
        onTiming: env.VITE_DEBUG
          ? ({ jobId, acceptedMs, firstBytesMs, firstAudioMs }) =>
              console.info(
                `[tts-timing] ${jobId} accepted=${acceptedMs.toFixed(0)}ms ` +
                  `firstBytes=${firstBytesMs.toFixed(0)}ms firstAudio=${firstAudioMs.toFixed(0)}ms`,
              )
          : undefined,
      });

    const scheduler = new AudioScheduler(makePlayer(), makePlayer(), [
      makePlayer(),
      makePlayer(),
      makePlayer(),
    ]);
    schedulerRef.current = scheduler;

    // One more player, for lines the user asks for by hand on the Voices page.
    registerTestPlayer(makePlayer());

    const removeCreateStream = window.electronAPI.createStream((request) => {
      useStore.getState().addLine(lineFromRequest(request));
      scheduler.enqueue(request);
    });
    const removeCancelStream = window.electronAPI.cancelStream(({ scope }) => {
      scheduler.cancel(scope);
    });
    const removeDialogueEvent = window.electronAPI.dialogueEvent((event) => {
      scheduler.handleDialogueEvent(event);
    });

    // The listeners above are in place: the main process may now connect to the
    // game plugin and start forwarding lines.
    window.electronAPI.playerReady();

    return () => {
      removeCreateStream();
      removeCancelStream();
      removeDialogueEvent();
      scheduler.cancel("all");
      schedulerRef.current = null;
      registerTestPlayer(null);
      audioContext?.close().catch(() => {});
      audioContext = null;
    };
  }, []);

  useEffect(() => {
    if (!("mediaSession" in navigator)) return;
    const actions = [
      "play",
      "pause",
      "stop",
      "seekbackward",
      "seekforward",
      "seekto",
      "previoustrack",
      "nexttrack",
    ] as const;
    for (const action of actions) {
      try {
        navigator.mediaSession.setActionHandler(action, () => {});
      } catch {
        // Some platforms do not support every media-session action.
      }
    }
  }, []);

  return null;
}
