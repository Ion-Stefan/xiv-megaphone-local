import { create } from "zustand";
import { DEFAULT_PORT } from "../shared/defaults";
import type { DictionaryEntry } from "../shared/dictionary";
import type { ConnectionStatus, LogLine, Preset } from "../shared/types";
import { type SpokenLine, withLine, withVoice } from "./lib/lines";

interface AppStore {
  presets: Preset[];
  activePresetId: string;
  connectionStatus: ConnectionStatus;
  port: number;
  startOnStartup: boolean;
  logs: LogLine[];
  volume: number;
  muted: boolean;
  /** Words the speech engine is given in another spelling. */
  dictionary: DictionaryEntry[];
  /** The lines the game sent most recently, newest first. */
  lines: SpokenLine[];
  setPresets: (presets: Preset[]) => void;
  setActivePresetId: (id: string) => void;
  setConnectionStatus: (status: ConnectionStatus) => void;
  setPort: (port: number) => void;
  setStartOnStartup: (enabled: boolean) => void;
  setVolume: (volume: number) => void;
  setMuted: (muted: boolean) => void;
  setDictionary: (dictionary: DictionaryEntry[]) => void;
  addLine: (line: SpokenLine) => void;
  setLineVoice: (id: string, voice: string | undefined) => void;
  clearLines: () => void;
  appendLog: (line: LogLine) => void;
}

export const useStore = create<AppStore>((set) => ({
  presets: [],
  activePresetId: "default",
  connectionStatus: "disconnected",
  port: DEFAULT_PORT,
  startOnStartup: false,
  logs: [],
  volume: 1.0,
  muted: false,
  dictionary: [],
  lines: [],
  setPresets: (presets) => set({ presets }),
  setActivePresetId: (activePresetId) => set({ activePresetId }),
  setConnectionStatus: (connectionStatus) => set({ connectionStatus }),
  setPort: (port) => set({ port }),
  setStartOnStartup: (startOnStartup) => set({ startOnStartup }),
  setVolume: (volume) => set({ volume }),
  setMuted: (muted) => set({ muted }),
  setDictionary: (dictionary) => set({ dictionary }),
  addLine: (line) => set((state) => ({ lines: withLine(state.lines, line) })),
  setLineVoice: (id, voice) => set((state) => ({ lines: withVoice(state.lines, id, voice) })),
  clearLines: () => set({ lines: [] }),
  appendLog: (line) => set((state) => ({ logs: [...state.logs, line] })),
}));

/** The profile in use. There is always one: "Default" exists even before anything was saved. */
export function activePreset(
  state: Pick<AppStore, "presets" | "activePresetId">,
): Preset | undefined {
  return (
    state.presets.find((preset) => preset.id === state.activePresetId) ??
    state.presets.find((preset) => preset.id === "default")
  );
}
