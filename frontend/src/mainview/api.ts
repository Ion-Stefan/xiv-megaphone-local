import { env } from "../shared/env";
import type { CreateStreamRequest } from "../shared/models";

/**
 * Client for the speech server on this computer (svc/local-tts).
 * No account, no tokens: plain HTTP to localhost.
 */

export interface CreateStreamResponse {
  streamId: string;
  /** Volume TextToTalk asked for this line (0..1). */
  gain: number;
  /** Sample rate of the PCM the stream carries. */
  sampleRate?: number;
  /** Voice the server picked, for the log. */
  voice?: string;
}

export const createStream = async (request: CreateStreamRequest): Promise<CreateStreamResponse> => {
  const res = await fetch(`${env.VITE_BACKEND_URL}/tts/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
  });

  if (!res.ok) {
    throw new Error(`Failed to create stream: ${res.status}`);
  }

  return await res.json();
};

/** Opens the line's audio: raw 16-bit little-endian mono PCM, sent as it is synthesised. */
export async function streamAudio(streamId: string, abortController: AbortController) {
  const res = await fetch(`${env.VITE_BACKEND_URL}/tts/stream/${streamId}?format=pcm`, {
    signal: abortController.signal,
  });

  if (!res.ok) {
    throw new Error(`Failed to fetch audio stream: ${res.status}`);
  }

  if (!res.body) {
    throw new Error("Failed to fetch audio stream: Response body is null");
  }

  return res.body.getReader();
}

export type BackendState = "ready" | "starting" | "offline";

export interface BackendHealth {
  state: BackendState;
  /** Why the engine could not start, when it reports a failure. */
  error?: string;
  voices?: number;
  device?: string;
}

/** How the speech server is doing. Never throws: an unreachable server is "offline". */
export async function getBackendHealth(): Promise<BackendHealth> {
  try {
    const res = await fetch(`${env.VITE_BACKEND_URL}/health`, {
      signal: AbortSignal.timeout(2000),
    });
    if (!res.ok) return { state: "offline" };
    const body = await res.json();
    if (body.error) return { state: "offline", error: String(body.error) };
    return {
      state: body.ready ? "ready" : "starting",
      voices: typeof body.voices === "number" ? body.voices : undefined,
      device: body.engine?.gpu ?? body.engine?.device,
    };
  } catch {
    return { state: "offline" };
  }
}

/** Where a voice's sound comes from. */
export type VoiceSource = "clip" | "standin" | "upload";

export interface VoiceInfo {
  /** e.g. "hyur_m_2" */
  id: string;
  /** A recording made for the voice, one of the model's own voices filling in, or a file of the user's. */
  source: VoiceSource;
  /** For an upload: what it took the place of ("" when it was added as an extra voice). */
  replaces: "" | "clip" | "standin";
  /** An upload is "quick" (works, from a fingerprint of the recording) until the server has encoded it. */
  quality: "full" | "quick";
  lufs: number | null;
}

export interface VoiceGroup {
  /** e.g. "hyur_m", "goblin", "alphinaud" */
  id: string;
  kind: "pool" | "named" | "custom";
  race?: string;
  gender?: string;
  archetype?: string;
  /** The group whose voices this one uses while it has none of its own. */
  borrow?: string;
  voices: VoiceInfo[];
  primary: string;
  speakers: string[];
  /** Id a newly added voice would get; null when the group is full. */
  next: string | null;
}

export interface VoiceCatalog {
  default: string;
  groups: VoiceGroup[];
  uploads: {
    /** Uploaded voices still in their quick version. */
    waiting: number;
    state: "idle" | "waiting" | "encoding";
    note: string;
  };
}

async function failure(res: Response, fallback: string): Promise<Error> {
  try {
    const body = await res.json();
    if (body && typeof body.error === "string") return new Error(body.error);
  } catch {
    // not JSON: fall through to the status code
  }
  return new Error(`${fallback}: ${res.status}`);
}

/** Every voice the speech server has, grouped by race, type or character. */
export async function getVoices(): Promise<VoiceCatalog> {
  const res = await fetch(`${env.VITE_BACKEND_URL}/voices`, { signal: AbortSignal.timeout(5000) });
  if (!res.ok) throw await failure(res, "Failed to list voices");
  return await res.json();
}

/**
 * Gives a voice the sound of an audio file (or adds the file as a new voice of its group).
 * Rejects with the server's explanation when the file cannot be used.
 */
export async function uploadVoiceClip(voiceId: string, file: Blob): Promise<VoiceGroup> {
  const res = await fetch(`${env.VITE_BACKEND_URL}/voices/${encodeURIComponent(voiceId)}/clip`, {
    method: "PUT",
    headers: { "Content-Type": "application/octet-stream" },
    body: file,
  });
  if (!res.ok) throw await failure(res, "Failed to upload the recording");
  return (await res.json()).group;
}

/** Removes an uploaded recording: the voice is what it was before (an added voice disappears). */
export async function removeVoiceClip(voiceId: string): Promise<VoiceGroup | null> {
  const res = await fetch(`${env.VITE_BACKEND_URL}/voices/${encodeURIComponent(voiceId)}/clip`, {
    method: "DELETE",
  });
  if (!res.ok) throw await failure(res, "Failed to remove the recording");
  return (await res.json()).group;
}
