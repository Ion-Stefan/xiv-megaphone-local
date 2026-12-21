import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../shared/env", () => ({
  env: { VITE_BACKEND_URL: "http://127.0.0.1:57576", VITE_DEBUG: false },
}));

import {
  createStream,
  getBackendHealth,
  getVoices,
  removeVoiceClip,
  streamAudio,
  uploadVoiceClip,
} from "./api";

const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("createStream", () => {
  it("posts the line to the local speech server without any credentials", async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ streamId: "abc", gain: 0.5, sampleRate: 44100 }), {
        status: 200,
      }),
    );

    const created = await createStream({
      text: "Well met.",
      speaker: "alphinaud",
      speakingRate: 1.2,
    });

    expect(created).toEqual({ streamId: "abc", gain: 0.5, sampleRate: 44100 });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://127.0.0.1:57576/tts/stream");
    expect(init.method).toBe("POST");
    expect(init.headers).toEqual({ "Content-Type": "application/json" });
    expect(JSON.parse(init.body)).toEqual({
      text: "Well met.",
      speaker: "alphinaud",
      speakingRate: 1.2,
    });
  });

  it("throws when the server rejects the line", async () => {
    fetchMock.mockResolvedValue(new Response("{}", { status: 503 }));
    await expect(createStream({ text: "x" })).rejects.toThrow("Failed to create stream: 503");
  });
});

describe("streamAudio", () => {
  it("asks for raw PCM and hands back a reader", async () => {
    fetchMock.mockResolvedValue(new Response(new Uint8Array([1, 2, 3, 4]), { status: 200 }));
    const ac = new AbortController();

    const reader = await streamAudio("abc", ac);
    const { value } = await reader.read();

    expect(fetchMock.mock.calls[0][0]).toBe("http://127.0.0.1:57576/tts/stream/abc?format=pcm");
    expect(fetchMock.mock.calls[0][1].signal).toBe(ac.signal);
    expect(Array.from(value ?? [])).toEqual([1, 2, 3, 4]);
  });

  it("throws on an unknown stream", async () => {
    fetchMock.mockResolvedValue(new Response("{}", { status: 404 }));
    await expect(streamAudio("nope", new AbortController())).rejects.toThrow(
      "Failed to fetch audio stream: 404",
    );
  });
});

describe("getBackendHealth", () => {
  it("reports a ready engine", async () => {
    fetchMock.mockResolvedValue(
      new Response(
        JSON.stringify({ ok: true, ready: true, voices: 171, engine: { gpu: "RTX 2070 SUPER" } }),
        { status: 200 },
      ),
    );
    expect(await getBackendHealth()).toEqual({
      state: "ready",
      voices: 171,
      device: "RTX 2070 SUPER",
    });
  });

  it("reports an engine that is still loading", async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ ok: true, ready: false }), { status: 200 }),
    );
    expect((await getBackendHealth()).state).toBe("starting");
  });

  it("reports an engine that failed to start, with the reason", async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ ok: false, ready: false, error: "no model" }), { status: 200 }),
    );
    expect(await getBackendHealth()).toEqual({ state: "offline", error: "no model" });
  });

  it("treats an unreachable server as offline instead of throwing", async () => {
    fetchMock.mockRejectedValue(new TypeError("fetch failed"));
    expect(await getBackendHealth()).toEqual({ state: "offline" });
  });
});

describe("voices", () => {
  const group = {
    id: "hyur_m",
    kind: "pool",
    race: "hyur",
    gender: "male",
    voices: [{ id: "hyur_m_1", source: "upload", replaces: "clip", quality: "quick", lufs: null }],
    primary: "hyur_m_1",
    speakers: [],
    next: "hyur_m_2",
  };

  it("lists what the speech server has", async () => {
    const catalog = {
      default: "narrator",
      groups: [group],
      uploads: { waiting: 1, state: "waiting", note: "" },
    };
    fetchMock.mockResolvedValue(new Response(JSON.stringify(catalog), { status: 200 }));

    expect(await getVoices()).toEqual(catalog);
    expect(fetchMock.mock.calls[0][0]).toBe("http://127.0.0.1:57576/voices");
  });

  it("uploads a recording as the body of a PUT for that voice", async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ voice: "hyur_m_1", group }), { status: 200 }),
    );
    const file = new Blob([new Uint8Array([1, 2, 3])], { type: "audio/wav" });

    expect(await uploadVoiceClip("hyur_m_1", file)).toEqual(group);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://127.0.0.1:57576/voices/hyur_m_1/clip");
    expect(init.method).toBe("PUT");
    expect(init.body).toBe(file);
  });

  it("passes on the server's reason when a recording cannot be used", async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ error: "The recording is silent." }), { status: 422 }),
    );
    await expect(uploadVoiceClip("hyur_m_1", new Blob([]))).rejects.toThrow(
      "The recording is silent.",
    );
  });

  it("falls back to the status code when the server gives no reason", async () => {
    fetchMock.mockResolvedValue(new Response("oops", { status: 500 }));
    await expect(getVoices()).rejects.toThrow("Failed to list voices: 500");
  });

  it("removes an uploaded recording with a DELETE", async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ voice: "hyur_m_1", group }), { status: 200 }),
    );

    expect(await removeVoiceClip("hyur_m_1")).toEqual(group);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://127.0.0.1:57576/voices/hyur_m_1/clip");
    expect(init.method).toBe("DELETE");
  });
});
