import type { ConnectionStatus, Preset } from "shared/types";
import { useStore } from "../store";

const api = window.electronAPI;

export const getPresets = (): Promise<Preset[]> => api.getPresets();
export const savePreset = (p: Preset): Promise<void> => api.savePreset(p);
export const deletePreset = (id: string): Promise<void> => api.deletePreset(id);
export const setActivePreset = (id: string): Promise<void> => api.setActivePreset(id);
export const getActivePreset = (): Promise<string> => api.getActivePreset();
export const getConnectionState = (): Promise<{ status: ConnectionStatus }> =>
  api.getConnectionState();
export const reconnect = (): Promise<void> => api.reconnect();
export const disconnect = (): Promise<void> => api.disconnect();
export const getPort = (): Promise<{ port: number }> => api.getPort();
export const setPort = (port: number): Promise<void> => api.setPort(port);
export const getStartOnStartup = (): Promise<{ enabled: boolean }> => api.getStartOnStartup();
export const setStartOnStartup = (en: boolean): Promise<void> => api.setStartOnStartup(en);
export const getVolume = (): Promise<{ volume: number }> => api.getVolume();
export const setVolume = (vol: number): Promise<void> => api.setVolume(vol);
export const getVersion = (): Promise<string> => api.getVersion();

api.onPresetsChanged(async (localPresets) => {
  useStore.getState().setPresets(localPresets);
  const activePresetId = await getActivePreset();
  useStore.getState().setActivePresetId(activePresetId);
});
api.onConnectionChanged((status) => useStore.getState().setConnectionStatus(status));
api.onLogLine((line) => useStore.getState().appendLog(line));
