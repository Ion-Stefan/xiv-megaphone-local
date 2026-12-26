import type { WebContents } from "electron";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Preset } from "../shared/types";

const created: Array<{
  onConnected?: () => void;
  onDisconnected?: () => void;
  dictionary?: unknown;
}> = [];
const dictionaryUpdates: unknown[] = [];
const disconnects: Array<ReturnType<typeof vi.fn>> = [];

vi.mock("../tts-client/index", () => ({
  TtsSocket: vi.fn(function FakeTtsSocket(options: {
    onConnected?: () => void;
    onDisconnected?: () => void;
    dictionary?: unknown;
  }) {
    created.push(options);
    const disconnect = vi.fn();
    disconnects.push(disconnect);
    return {
      disconnect,
      updatePreset: vi.fn(),
      updateDictionary: (entries: unknown) => dictionaryUpdates.push(entries),
    };
  }),
}));

import { TtsManager } from "./tts-manager";

const preset = { id: "default", name: "Default", speakingRate: 1, voiceOverrides: {} } as Preset;
const webContents = {} as WebContents;

describe("TtsManager", () => {
  beforeEach(() => {
    created.length = 0;
    disconnects.length = 0;
    dictionaryUpdates.length = 0;
  });

  it("can connect after an attempt that came before the window was registered", () => {
    const statuses: string[] = [];
    const manager = new TtsManager((status) => statuses.push(status));

    expect(() => manager.connect({ port: 57575, preset })).toThrow("WebContents not set");
    expect(manager.getStatus()).toBe("disconnected");
    expect(created).toHaveLength(0);

    manager.setWebContents(webContents);
    manager.connect({ port: 57575, preset });
    expect(manager.getStatus()).toBe("connecting");
    expect(created).toHaveLength(1);

    created[0].onConnected?.();
    expect(statuses).toEqual(["connecting", "connected"]);
  });

  it("does not open a second socket while one is connecting or connected", () => {
    const manager = new TtsManager(() => {});
    manager.setWebContents(webContents);
    manager.connect({ port: 57575, preset });
    manager.connect({ port: 57575, preset });
    created[0].onConnected?.();
    manager.connect({ port: 57575, preset });
    expect(created).toHaveLength(1);
  });

  it("retires a socket that is still retrying before opening a new one", () => {
    const manager = new TtsManager(() => {});
    manager.setWebContents(webContents);
    manager.connect({ port: 57575, preset });
    created[0].onDisconnected?.(); // refused; the socket goes on retrying by itself

    manager.connect({ port: 57575, preset }); // e.g. the Reconnect button
    expect(created).toHaveLength(2);
    expect(disconnects[0]).toHaveBeenCalledTimes(1);
    expect(disconnects[1]).not.toHaveBeenCalled();
  });

  it("reports the drop when the game goes away", () => {
    const statuses: string[] = [];
    const manager = new TtsManager((status) => statuses.push(status));
    manager.setWebContents(webContents);
    manager.connect({ port: 57575, preset });
    created[0].onConnected?.();
    created[0].onDisconnected?.();
    expect(statuses).toEqual(["connecting", "connected", "disconnected"]);
  });

  it("hands the dictionary to the socket, also one that changed while there was no connection", () => {
    const words = [
      {
        id: "1",
        word: "Coerthas",
        sayAs: "Ko-er-thass",
        wholeWord: true,
        matchCase: false,
        enabled: true,
      },
    ];
    const manager = new TtsManager(() => {});
    manager.setWebContents(webContents);

    manager.updateDictionary(words);
    manager.connect({ port: 57575, preset });
    expect(created[0].dictionary).toEqual(words);

    manager.updateDictionary([]);
    expect(dictionaryUpdates).toEqual([[]]);
  });
});
