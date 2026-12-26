import { contextBridge, type IpcRendererEvent, ipcRenderer } from "electron";
import type { DictionaryEntry } from "../shared/dictionary";
import type { SupportedLanguage } from "../shared/i18n/types";
import type { CancelScopePayload, DialogueEvent, PlaybackRequest } from "../shared/playback";
import type { ConnectionStatus, LogLine, Preset } from "../shared/types";

/** Calls `cb` with whatever the main process sends on `channel`; returns how to stop listening. */
function listen<T>(channel: string, cb: (payload: T) => void): () => void {
  const handler = (_: IpcRendererEvent, payload: T) => cb(payload);
  ipcRenderer.on(channel, handler);
  return () => ipcRenderer.removeListener(channel, handler);
}

contextBridge.exposeInMainWorld("electronAPI", {
  getPresets: () => ipcRenderer.invoke("getPresets"),
  savePreset: (preset: Preset) => ipcRenderer.invoke("savePreset", preset),
  deletePreset: (id: string) => ipcRenderer.invoke("deletePreset", id),
  setActivePreset: (id: string) => ipcRenderer.invoke("setActivePreset", id),
  getActivePreset: () => ipcRenderer.invoke("getActivePreset"),
  getDictionary: () => ipcRenderer.invoke("getDictionary"),
  saveDictionary: (entries: DictionaryEntry[]) => ipcRenderer.invoke("saveDictionary", entries),
  getConnectionState: () => ipcRenderer.invoke("getConnectionState"),
  reconnect: () => ipcRenderer.invoke("reconnect"),
  disconnect: () => ipcRenderer.invoke("disconnect"),
  getPort: () => ipcRenderer.invoke("getPort"),
  setPort: (port: number) => ipcRenderer.invoke("setPort", port),
  getStartOnStartup: () => ipcRenderer.invoke("getStartOnStartup"),
  setStartOnStartup: (enabled: boolean) => ipcRenderer.invoke("setStartOnStartup", enabled),
  getVolume: () => ipcRenderer.invoke("getVolume"),
  setVolume: (volume: number) => ipcRenderer.invoke("setVolume", volume),
  onDictionaryChanged: (cb: (entries: DictionaryEntry[]) => void) =>
    listen("onDictionaryChanged", cb),
  onPresetsChanged: (cb: (presets: Preset[]) => void) => listen("onPresetsChanged", cb),
  onConnectionChanged: (cb: (status: ConnectionStatus) => void) =>
    listen("onConnectionChanged", cb),
  onLogLine: (cb: (line: LogLine) => void) => listen("onLogLine", cb),
  createStream: (cb: (payload: PlaybackRequest) => void) => listen("createStream", cb),
  cancelStream: (cb: (payload: CancelScopePayload) => void) => listen("cancelStream", cb),
  dialogueEvent: (cb: (event: DialogueEvent) => void) => listen("dialogueEvent", cb),
  playerReady: () => ipcRenderer.invoke("playerReady"),
  getVersion: () => ipcRenderer.invoke("app:get-version"),
  shellOpenExternal: (url: string) => ipcRenderer.invoke("shellOpenExternal", url),
  getI18nState: () => ipcRenderer.invoke("app:get-i18n-state"),
  setLanguage: (language: SupportedLanguage | null) =>
    ipcRenderer.invoke("app:set-language", language),
});
