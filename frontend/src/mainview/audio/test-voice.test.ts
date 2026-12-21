import { afterEach, describe, expect, it, vi } from "vitest";
import type { PlaybackRequest } from "../../shared/playback";
import type { StreamPlayer } from "./stream-player";
import { playTestLine, registerTestPlayer, stopTestLine } from "./test-voice";

function fakePlayer() {
  const played: PlaybackRequest[] = [];
  const cancel = vi.fn();
  const player = {
    play: (request: PlaybackRequest) => {
      played.push(request);
      return { jobId: request.id, finished: new Promise(() => {}), cancel: vi.fn() };
    },
    cancel,
  } as unknown as StreamPlayer;
  return { player, played, cancel };
}

afterEach(() => registerTestPlayer(null));

describe("test lines from the Voices page", () => {
  it("cannot be played before the audio output exists", () => {
    expect(playTestLine("Well met.", "hyur_m_1")).toBeNull();
  });

  it("are spoken in exactly the voice that was asked for", () => {
    const { player, played } = fakePlayer();
    registerTestPlayer(player);

    const playback = playTestLine("Well met.", "elezen_f_2");

    expect(playback?.jobId).toBe(played[0].id);
    expect(played[0].tts).toEqual({
      text: "Well met.",
      voice: "elezen_f_2",
      source: "None",
      volume: 1,
    });
    expect(played[0].audioClass).toBe("npc");
  });

  it("get a new id each time, so no line is mistaken for another", () => {
    const { player, played } = fakePlayer();
    registerTestPlayer(player);
    playTestLine("One.", "hyur_m_1");
    playTestLine("Two.", "hyur_m_1");
    expect(played[0].id).not.toBe(played[1].id);
  });

  it("can be stopped, and stop when the output goes away", () => {
    const { player, cancel } = fakePlayer();
    registerTestPlayer(player);
    stopTestLine();
    expect(cancel).toHaveBeenCalledTimes(1);
    registerTestPlayer(null);
    expect(cancel).toHaveBeenCalledTimes(2);
    expect(playTestLine("Well met.", "hyur_m_1")).toBeNull();
  });
});
