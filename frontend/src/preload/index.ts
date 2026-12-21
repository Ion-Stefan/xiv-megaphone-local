import { contextBridge, ipcRenderer } from "electron";
import type { SupportedLanguage } from "../shared/i18n/types";
import type { CancelScopePayload, DialogueEvent, PlaybackRequest } from "../shared/playback";
import type { ConnectionStatus, LogLine, Preset } from "../shared/types";

contextBridge.exposeInMainWorld("electronAPI", {
  getPresets: () => ipcRenderer.invoke("getPresets"),
  savePreset: (preset: Preset) => ipcRenderer.invoke("savePreset", preset),
  deletePreset: (id: string) => ipcRenderer.invoke("deletePreset", id),
  setActivePreset: (id: string) => ipcRenderer.invoke("setActivePreset", id),
  getActivePreset: () => ipcRenderer.invoke("getActivePreset"),
  getConnectionState: () => ipcRenderer.invoke("getConnectionState"),
  reconnect: () => ipcRenderer.invoke("reconnect"),
  disconnect: () => ipcRenderer.invoke("disconnect"),
  getPort: () => ipcRenderer.invoke("getPort"),
  setPort: (port: number) => ipcRenderer.invoke("setPort", port),
  getStartOnStartup: () => ipcRenderer.invoke("getStartOnStartup"),
  setStartOnStartup: (enabled: boolean) => ipcRenderer.invoke("setStartOnStartup", enabled),
  getVolume: () => ipcRenderer.invoke("getVolume"),
  setVolume: (volume: number) => ipcRenderer.invoke("setVolume", volume),
  onPresetsChanged: (cb: (presets: Preset[]) => void) => {
    const handler = (_, d) => cb(d);
    ipcRenderer.on("onPresetsChanged", handler);
    return () => ipcRenderer.removeListener("onPresetsChanged", handler);
  },
  onConnectionChanged: (cb: (status: ConnectionStatus) => void) => {
    const handler = (_, d) => cb(d);
    ipcRenderer.on("onConnectionChanged", handler);
    return () => ipcRenderer.removeListener("onConnectionChanged", handler);
  },
  onLogLine: (cb: (line: LogLine) => void) => {
    const handler = (_, d) => cb(d);
    ipcRenderer.on("onLogLine", handler);
    return () => ipcRenderer.removeListener("onLogLine", handler);
  },
  createStream: (cb: (payload: PlaybackRequest) => void) => {
    const handler = (_, d) => cb(d);
    ipcRenderer.on("createStream", handler);
    return () => ipcRenderer.removeListener("createStream", handler);
  },
  cancelStream: (cb: (payload: CancelScopePayload) => void) => {
    const handler = (_, d) => cb(d);
    ipcRenderer.on("cancelStream", handler);
    return () => ipcRenderer.removeListener("cancelStream", handler);
  },
  dialogueEvent: (cb: (event: DialogueEvent) => void) => {
    const handler = (_, d) => cb(d);
    ipcRenderer.on("dialogueEvent", handler);
    return () => ipcRenderer.removeListener("dialogueEvent", handler);
  },
  playerReady: () => ipcRenderer.invoke("playerReady"),
  getVersion: () => ipcRenderer.invoke("app:get-version"),
  shellOpenExternal: (url: string) => ipcRenderer.invoke("shellOpenExternal", url),
  getI18nState: () => ipcRenderer.invoke("app:get-i18n-state"),
  setLanguage: (language: SupportedLanguage | null) =>
    ipcRenderer.invoke("app:set-language", language),
});
