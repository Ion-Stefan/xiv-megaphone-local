import type { CreateStreamRequest } from "../../shared/models";
import type { PlaybackRequest } from "../../shared/playback";

/**
 * Plays one line of speech from the local speech server with as little delay
 * as the platform allows.
 *
 * The server streams raw 16-bit PCM while it synthesises. Each piece is
 * scheduled on a long-lived Web Audio context the moment it arrives, back to
 * back with the piece before it. There is no container to parse, no decoder
 * and no media element waiting for "enough" data: the first samples are
 * audible roughly one audio callback after they are received.
 */

export type StreamPlayerResult =
  | { kind: "completed" }
  | { kind: "cancelled" }
  | { kind: "errored"; error: Error };

export interface StreamPlayback {
  jobId: string;
  finished: Promise<StreamPlayerResult>;
  cancel(): void;
}

export interface CreatedStream {
  streamId: string;
  gain: number;
  sampleRate?: number;
  /** The voice the speech server chose for the line. */
  voice?: string;
}

/** How long a line took to become audible, measured from when the game sent it. */
export interface PlaybackTiming {
  jobId: string;
  /** Until the speech server accepted the line. */
  acceptedMs: number;
  /** Until the first audio bytes arrived. */
  firstBytesMs: number;
  /** Until the first sample reaches the audio device's queue. */
  firstAudioMs: number;
}

export interface StreamPlayerDeps {
  createStream(request: CreateStreamRequest): Promise<CreatedStream>;

  streamAudio(
    streamId: string,
    abortController: AbortController,
  ): Promise<ReadableStreamDefaultReader<Uint8Array>>;

  /**
   * The shared output context, running at `sampleRate` so the PCM is played
   * without resampling. It is created once and kept: opening an audio device
   * per line would cost tens of milliseconds every time.
   */
  getAudioContext(sampleRate: number): AudioContext;
  getSpeakingRate(): number;
  getVolume(): number;
  getMuted(): boolean;
  subscribeAudioSettings?: (listener: () => void) => () => void;
  onPlaybackEvent?: (event: "complete" | "cancel") => void;
  onTiming?: (timing: PlaybackTiming) => void;
  /** Called once the speech server has accepted a line, with what it answered. */
  onAccepted?: (jobId: string, stream: CreatedStream) => void;
}

const DEFAULT_SAMPLE_RATE = 44100;
/** Head start for a buffer that would otherwise be scheduled in the past. */
const START_LEAD_SECONDS = 0.01;
/** The first buffer is scheduled as soon as this much audio has arrived... */
const FIRST_BUFFER_SECONDS = 0.02;
/** ...later ones are gathered into pieces of this size to keep seams rare. */
const BUFFER_SECONDS = 0.08;

export class StreamPlayer {
  private deps: StreamPlayerDeps;
  private gen = 0;
  private currentJob: StreamPlayback | null = null;

  constructor(deps: StreamPlayerDeps) {
    this.deps = deps;
  }

  play(job: PlaybackRequest): StreamPlayback {
    const gen = ++this.gen;
    const ac = new AbortController();
    let settled = false;
    let teardown = () => {};
    let resolveFinished: (result: StreamPlayerResult) => void = () => {};
    const finished = new Promise<StreamPlayerResult>((resolve) => {
      resolveFinished = resolve;
    });

    const settle = (result: StreamPlayerResult) => {
      if (settled) return;
      settled = true;
      teardown();
      resolveFinished(result);
    };

    const playback: StreamPlayback = {
      jobId: job.id,
      finished,
      cancel: () => {
        if (settled) return;
        ac.abort();
        this.deps.onPlaybackEvent?.("cancel");
        settle({ kind: "cancelled" });
      },
    };

    if (this.currentJob) {
      this.currentJob.cancel();
    }
    this.currentJob = playback;

    this.run(job, gen, ac, settle, (fn) => {
      teardown = fn;
    });

    return playback;
  }

  cancel(): void {
    this.currentJob?.cancel();
    this.currentJob = null;
  }

  private async run(
    job: PlaybackRequest,
    gen: number,
    ac: AbortController,
    settle: (result: StreamPlayerResult) => void,
    setTeardown: (teardown: () => void) => void,
  ): Promise<void> {
    const stale = () => gen !== this.gen || ac.signal.aborted;

    try {
      const created = await this.deps.createStream({
        ...job.tts,
        speakingRate: this.deps.getSpeakingRate(),
      });
      const { streamId, gain, sampleRate } = created;
      this.deps.onAccepted?.(job.id, created);

      const acceptedMs = Date.now() - job.receivedAt;

      if (stale()) {
        settle({ kind: "cancelled" });
        return;
      }

      const rate = sampleRate ?? DEFAULT_SAMPLE_RATE;
      const ctx = this.deps.getAudioContext(rate);
      if (ctx.state === "suspended") {
        ctx.resume().catch(() => {});
      }

      const gainNode = ctx.createGain();
      const updateGain = () => {
        gainNode.gain.value = gain * (this.deps.getMuted() ? 0 : this.deps.getVolume());
      };
      updateGain();
      const unsubscribeAudioSettings = this.deps.subscribeAudioSettings?.(updateGain);
      gainNode.connect(ctx.destination);

      const sources = new Set<AudioBufferSourceNode>();
      setTeardown(() => {
        unsubscribeAudioSettings?.();
        for (const source of sources) {
          source.onended = null;
          try {
            source.stop();
          } catch {
            // Never started, or already finished.
          }
          source.disconnect();
        }
        sources.clear();
        gainNode.disconnect();
      });

      const reader = await this.deps.streamAudio(streamId, ac);

      let nextTime = 0; // context time at which the next buffer starts
      let lastSource: AudioBufferSourceNode | null = null;
      let pending: Uint8Array[] = [];
      let pendingBytes = 0;
      let started = false;
      let firstBytesMs: number | null = null;

      const schedule = (bytes: Uint8Array) => {
        const frames = bytes.byteLength >> 1;
        if (frames === 0) return;
        // Copy into an aligned buffer: a network chunk can start at an odd offset.
        const pcm = new Int16Array(frames);
        new Uint8Array(pcm.buffer).set(bytes.subarray(0, frames * 2));
        const buffer = ctx.createBuffer(1, frames, rate);
        const channel = buffer.getChannelData(0);
        for (let i = 0; i < frames; i++) {
          channel[i] = pcm[i] / 32768;
        }

        const source = ctx.createBufferSource();
        source.buffer = buffer;
        source.connect(gainNode);
        // Normally buffers follow each other exactly. At the start, or if the
        // stream ever falls behind playback, restart just ahead of "now".
        const now = ctx.currentTime;
        if (nextTime < now + 0.002) {
          nextTime = now + START_LEAD_SECONDS;
        }
        source.onended = () => {
          sources.delete(source);
          source.disconnect();
        };
        source.start(nextTime);
        if (!started) {
          this.deps.onTiming?.({
            jobId: job.id,
            acceptedMs,
            firstBytesMs: firstBytesMs ?? acceptedMs,
            firstAudioMs: Date.now() - job.receivedAt + (nextTime - now) * 1000,
          });
        }
        nextTime += frames / rate;
        sources.add(source);
        lastSource = source;
        started = true;
      };

      const flush = (everything: boolean) => {
        const wanted = Math.round((started ? BUFFER_SECONDS : FIRST_BUFFER_SECONDS) * rate) * 2;
        if (pendingBytes < 2 || (!everything && pendingBytes < wanted)) return;
        const usable = pendingBytes & ~1; // whole samples only
        const joined = new Uint8Array(pendingBytes);
        let at = 0;
        for (const part of pending) {
          joined.set(part, at);
          at += part.byteLength;
        }
        schedule(joined.subarray(0, usable));
        pending = usable < pendingBytes ? [joined.subarray(usable)] : [];
        pendingBytes -= usable;
      };

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        if (stale()) return;
        if (value?.byteLength) {
          firstBytesMs ??= Date.now() - job.receivedAt;
          pending.push(value);
          pendingBytes += value.byteLength;
          flush(false);
        }
      }
      flush(true);

      if (stale()) return;

      // The stream is complete; the line is finished when its last buffer has played.
      const tail: AudioBufferSourceNode | null = lastSource;
      if (tail) {
        await new Promise<void>((resolve) => {
          const finish = () => {
            ac.signal.removeEventListener("abort", finish);
            clearTimeout(timer);
            resolve();
          };
          const remainingMs = Math.max(0, (nextTime - ctx.currentTime) * 1000);
          // `ended` is the precise signal; the timer covers a context that was closed under us.
          const timer = setTimeout(finish, remainingMs + 250);
          (tail as AudioBufferSourceNode).addEventListener("ended", finish, { once: true });
          ac.signal.addEventListener("abort", finish, { once: true });
        });
      }

      if (stale()) {
        settle({ kind: "cancelled" });
        return;
      }

      this.deps.onPlaybackEvent?.("complete");
      settle({ kind: "completed" });
    } catch (err: unknown) {
      if (err instanceof Error && err.name !== "AbortError") {
        settle({ kind: "errored", error: err });
      } else {
        settle({ kind: "cancelled" });
      }
    }
  }
}
