import type { CreateStreamRequest } from "../../shared/models";
import type { StreamPlayback, StreamPlayer } from "./stream-player";

/**
 * Lets the Voices page speak a line in a voice of its choosing, through the same
 * output as game dialogue (same volume, same speaking rate), without going
 * through the game.
 */

let player: StreamPlayer | null = null;
let counter = 0;

/** Called by the audio player once the output exists (and with null when it goes away). */
export function registerTestPlayer(next: StreamPlayer | null): void {
  player?.cancel();
  player = next;
}

/** Speaks `text` in `voice`. A test line already playing is cut off. Null if audio is not up yet. */
export function playTestLine(text: string, voice: string): StreamPlayback | null {
  if (!player) return null;
  return player.play({
    id: `test_${Date.now()}_${++counter}`,
    receivedAt: Date.now(),
    audioClass: "npc",
    source: "None",
    chatType: null,
    tts: { text, voice, source: "None", volume: 1 },
  });
}

/**
 * Speaks a line again the way the game sent it (speaker, race, gender), so that it gets
 * the voice it had. A test line already playing is cut off. Null if audio is not up yet.
 */
export function replayLine(tts: CreateStreamRequest): StreamPlayback | null {
  if (!player) return null;
  return player.play({
    id: `test_${Date.now()}_${++counter}`,
    receivedAt: Date.now(),
    audioClass: "npc",
    source: "None",
    chatType: null,
    tts: { ...tts, source: "None", volume: 1 },
  });
}

export function stopTestLine(): void {
  player?.cancel();
}
