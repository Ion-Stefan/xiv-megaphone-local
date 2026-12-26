import { beforeEach, describe, expect, it, vi } from "vitest";
import type { PlaybackRequest } from "../../shared/playback";
import { StreamPlayer, type StreamPlayerDeps } from "./stream-player";

const RATE = 44100;

class FakeSource {
  buffer: { length: number; data: Float32Array } | null = null;
  onended: (() => void) | null = null;
  startedAt: number | null = null;
  stopped = false;
  connected = false;
  private listeners: Array<() => void> = [];

  connect() {
    this.connected = true;
  }
  disconnect() {
    this.connected = false;
  }
  start(when: number) {
    this.startedAt = when;
  }
  stop() {
    this.stopped = true;
  }
  addEventListener(_event: string, listener: () => void) {
    this.listeners.push(listener);
  }
  /** Simulates the buffer reaching its end. */
  end() {
    this.onended?.();
    for (const listener of this.listeners.splice(0)) listener();
  }
}

function makeContext() {
  const sources: FakeSource[] = [];
  const gain = { gain: { value: -1 }, connect: vi.fn(), disconnect: vi.fn() };
  const ctx = {
    currentTime: 5,
    state: "running",
    sampleRate: RATE,
    destination: {},
    resume: vi.fn(() => Promise.resolve()),
    createGain: vi.fn(() => gain),
    createBuffer: vi.fn((_channels: number, length: number) => {
      const data = new Float32Array(length);
      return { length, data, getChannelData: () => data };
    }),
    createBufferSource: vi.fn(() => {
      const source = new FakeSource();
      sources.push(source);
      return source;
    }),
  };
  return { ctx, sources, gain };
}

/** A reader whose chunks the test hands out one at a time. */
function makeReader() {
  const waiting: Array<(r: { done: boolean; value?: Uint8Array }) => void> = [];
  const queued: Array<{ done: boolean; value?: Uint8Array }> = [];
  const deliver = (r: { done: boolean; value?: Uint8Array }) => {
    const next = waiting.shift();
    if (next) next(r);
    else queued.push(r);
  };
  return {
    reader: {
      read: () =>
        new Promise<{ done: boolean; value?: Uint8Array }>((resolve) => {
          const r = queued.shift();
          if (r) resolve(r);
          else waiting.push(resolve);
        }),
    } as unknown as ReadableStreamDefaultReader<Uint8Array>,
    push: (bytes: Uint8Array) => deliver({ done: false, value: bytes }),
    end: () => deliver({ done: true }),
  };
}

/** `frames` samples of 16-bit PCM, every sample equal to `value`. */
function pcm(frames: number, value = 16384): Uint8Array {
  const samples = new Int16Array(frames).fill(value);
  return new Uint8Array(samples.buffer);
}

const flush = async () => {
  for (let i = 0; i < 10; i++) await Promise.resolve();
};

function makeJob(id = "job-1"): PlaybackRequest {
  return {
    id,
    receivedAt: 0,
    audioClass: "npc",
    source: "AddonTalk",
    chatType: null,
    tts: { text: "Well met.", speaker: "alphinaud" },
  };
}

function setup(overrides: Partial<StreamPlayerDeps> = {}) {
  const audio = makeContext();
  const stream = makeReader();
  let volume = 0.8;
  let muted = false;
  const settingsListeners = new Set<() => void>();
  const deps: StreamPlayerDeps = {
    createStream: vi.fn(async () => ({ streamId: "s1", gain: 0.5, sampleRate: RATE })),
    streamAudio: vi.fn(async () => stream.reader),
    getAudioContext: vi.fn(() => audio.ctx as unknown as AudioContext),
    getSpeakingRate: () => 1.25,
    getVolume: () => volume,
    getMuted: () => muted,
    subscribeAudioSettings: (listener) => {
      settingsListeners.add(listener);
      return () => settingsListeners.delete(listener);
    },
    onPlaybackEvent: vi.fn(),
    ...overrides,
  };
  return {
    deps,
    audio,
    stream,
    player: new StreamPlayer(deps),
    setVolume: (v: number) => {
      volume = v;
      for (const l of settingsListeners) l();
    },
    setMuted: (m: boolean) => {
      muted = m;
      for (const l of settingsListeners) l();
    },
    settingsListeners,
  };
}

describe("StreamPlayer", () => {
  beforeEach(() => {
    vi.useRealTimers();
  });

  it("asks the server for the line at the preset's speaking rate", async () => {
    const { player, deps } = setup();
    player.play(makeJob());
    await flush();
    expect(deps.createStream).toHaveBeenCalledWith({
      text: "Well met.",
      speaker: "alphinaud",
      speakingRate: 1.25,
    });
    expect(deps.getAudioContext).toHaveBeenCalledWith(RATE);
  });

  it("reports which voice the server chose for the line", async () => {
    const onAccepted = vi.fn();
    const { player } = setup({
      createStream: vi.fn(async () => ({
        streamId: "s1",
        gain: 0.5,
        sampleRate: RATE,
        voice: "alphinaud_1",
      })),
      onAccepted,
    });
    player.play(makeJob("job-7"));
    await flush();
    expect(onAccepted).toHaveBeenCalledWith(
      "job-7",
      expect.objectContaining({ voice: "alphinaud_1" }),
    );
  });

  it("schedules the first audio as soon as a small amount has arrived", async () => {
    const { player, audio, stream } = setup();
    player.play(makeJob());
    await flush();

    stream.push(pcm(2205)); // 50 ms
    await flush();

    expect(audio.sources).toHaveLength(1);
    const [first] = audio.sources;
    expect(first.buffer?.length).toBe(2205);
    // just ahead of "now", never in the past and never far in the future
    expect(first.startedAt).toBeGreaterThan(5);
    expect(first.startedAt).toBeLessThanOrEqual(5.02);
    expect(first.buffer?.data[0]).toBeCloseTo(0.5, 5);
  });

  it("reports once per line how long the first audio took", async () => {
    const onTiming = vi.fn();
    const { player, stream } = setup({ onTiming });
    const job = { ...makeJob(), receivedAt: Date.now() - 40 };
    player.play(job);
    await flush();
    stream.push(pcm(4410));
    await flush();
    stream.push(pcm(4410));
    await flush();

    expect(onTiming).toHaveBeenCalledTimes(1);
    const timing = onTiming.mock.calls[0][0];
    expect(timing.jobId).toBe("job-1");
    expect(timing.acceptedMs).toBeGreaterThanOrEqual(40);
    expect(timing.firstBytesMs).toBeGreaterThanOrEqual(timing.acceptedMs);
    // includes the few milliseconds of scheduling head start
    expect(timing.firstAudioMs).toBeGreaterThan(timing.firstBytesMs);
    expect(timing.firstAudioMs).toBeLessThan(timing.firstBytesMs + 50);
  });

  it("plays consecutive pieces back to back with no gap or overlap", async () => {
    const { player, audio, stream } = setup();
    player.play(makeJob());
    await flush();

    stream.push(pcm(4410)); // 100 ms
    await flush();
    stream.push(pcm(8820)); // 200 ms
    await flush();
    stream.push(pcm(4410));
    await flush();

    expect(audio.sources).toHaveLength(3);
    const [a, b, c] = audio.sources;
    expect(b.startedAt).toBeCloseTo((a.startedAt ?? 0) + 4410 / RATE, 9);
    expect(c.startedAt).toBeCloseTo((b.startedAt ?? 0) + 8820 / RATE, 9);
  });

  it("joins chunks that split a sample across the network boundary", async () => {
    const { player, audio, stream } = setup();
    player.play(makeJob());
    await flush();

    const bytes = pcm(3000, 8192);
    stream.push(bytes.subarray(0, 2001)); // odd length: half a sample is left over
    await flush();
    stream.push(bytes.subarray(2001));
    await flush();
    stream.end();
    await flush();

    const total = audio.sources.reduce((n, s) => n + (s.buffer?.length ?? 0), 0);
    expect(total).toBe(3000);
    for (const source of audio.sources) {
      for (const sample of source.buffer?.data ?? []) expect(sample).toBeCloseTo(0.25, 5);
    }
  });

  it("holds back a sliver of audio until there is enough to start cleanly", async () => {
    const { player, audio, stream } = setup();
    player.play(makeJob());
    await flush();

    stream.push(pcm(200)); // 4.5 ms: not worth a buffer of its own
    await flush();
    expect(audio.sources).toHaveLength(0);

    stream.end(); // ...unless it is all there is
    await flush();
    expect(audio.sources).toHaveLength(1);
    expect(audio.sources[0].buffer?.length).toBe(200);
  });

  it("restarts just ahead of now when the stream falls behind playback", async () => {
    const { player, audio, stream } = setup();
    player.play(makeJob());
    await flush();

    stream.push(pcm(4410));
    await flush();
    audio.ctx.currentTime = 9; // long after the first piece finished
    stream.push(pcm(4410));
    await flush();

    expect(audio.sources[1].startedAt).toBeGreaterThan(9);
    expect(audio.sources[1].startedAt).toBeLessThanOrEqual(9.02);
  });

  it("completes when the last buffer has finished playing", async () => {
    const { player, audio, stream, deps } = setup();
    const playback = player.play(makeJob());
    await flush();

    stream.push(pcm(4410));
    await flush();
    stream.end();
    await flush();

    let result: unknown = null;
    playback.finished.then((r) => {
      result = r;
    });
    await flush();
    expect(result).toBeNull(); // still audible

    audio.sources[0].end();
    await flush();
    expect(result).toEqual({ kind: "completed" });
    expect(deps.onPlaybackEvent).toHaveBeenCalledWith("complete");
    expect(audio.gain.disconnect).toHaveBeenCalled();
  });

  it("applies the line's gain and the app volume, and follows changes while playing", async () => {
    const { player, audio, setVolume, setMuted } = setup();
    player.play(makeJob());
    await flush();

    expect(audio.gain.gain.value).toBeCloseTo(0.4, 6); // 0.5 line gain * 0.8 volume
    setVolume(0.5);
    expect(audio.gain.gain.value).toBeCloseTo(0.25, 6);
    setMuted(true);
    expect(audio.gain.gain.value).toBe(0);
  });

  it("stops everything at once when cancelled", async () => {
    const { player, audio, stream, deps, settingsListeners } = setup();
    const playback = player.play(makeJob());
    await flush();
    stream.push(pcm(4410));
    await flush();

    playback.cancel();

    expect(await playback.finished).toEqual({ kind: "cancelled" });
    expect(audio.sources[0].stopped).toBe(true);
    expect(deps.onPlaybackEvent).toHaveBeenCalledWith("cancel");
    expect(settingsListeners.size).toBe(0);

    // audio that arrives afterwards is ignored
    stream.push(pcm(4410));
    await flush();
    expect(audio.sources).toHaveLength(1);
  });

  it("cancels the line that is playing when a new one starts", async () => {
    const { player, audio, stream } = setup();
    const first = player.play(makeJob("one"));
    await flush();
    stream.push(pcm(4410));
    await flush();

    player.play(makeJob("two"));

    expect(await first.finished).toEqual({ kind: "cancelled" });
    expect(audio.sources[0].stopped).toBe(true);
  });

  it("does not open the stream for a line cancelled before the server answered", async () => {
    let answer: (v: { streamId: string; gain: number }) => void = () => {};
    const createStream = vi.fn(
      () =>
        new Promise<{ streamId: string; gain: number }>((resolve) => {
          answer = resolve;
        }),
    );
    const { player, deps } = setup({ createStream });
    const playback = player.play(makeJob());
    await flush();

    playback.cancel();
    answer({ streamId: "late", gain: 1 });
    await flush();

    expect(await playback.finished).toEqual({ kind: "cancelled" });
    expect(deps.streamAudio).not.toHaveBeenCalled();
  });

  it("reports an error when the server cannot be reached", async () => {
    const { player } = setup({
      createStream: vi.fn(async () => {
        throw new Error("Failed to create stream: 503");
      }),
    });
    const result = await player.play(makeJob()).finished;
    expect(result.kind).toBe("errored");
  });

  it("resumes a suspended audio context", async () => {
    const { player, audio } = setup();
    audio.ctx.state = "suspended";
    player.play(makeJob());
    await flush();
    expect(audio.ctx.resume).toHaveBeenCalled();
  });
});
