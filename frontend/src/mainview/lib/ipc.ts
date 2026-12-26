import type { DictionaryEntry } from "shared/dictionary";
import type { ConnectionStatus, Preset } from "shared/types";
import { useStore } from "../store";

const api = window.electronAPI;

export const getPresets = (): Promise<Preset[]> => api.getPresets();
export const savePreset = (p: Preset): Promise<void> => api.savePreset(p);
export const deletePreset = (id: string): Promise<void> => api.deletePreset(id);
export const setActivePreset = (id: string): Promise<void> => api.setActivePreset(id);
export const getActivePreset = (): Promise<string> => api.getActivePreset();
export const getDictionary = (): Promise<DictionaryEntry[]> => api.getDictionary();

/** Saves the whole dictionary. It applies from the next line the game sends. */
export async function saveDictionary(entries: DictionaryEntry[]): Promise<DictionaryEntry[]> {
  // Shown at once; the main process answers with the list as it was stored.
  useStore.getState().setDictionary(entries);
  const saved = await api.saveDictionary(entries);
  useStore.getState().setDictionary(saved);
  return saved;
}

/** Saves a profile and shows the change without waiting for the main process to report it. */
export async function updatePreset(preset: Preset): Promise<void> {
  const { presets, setPresets } = useStore.getState();
  setPresets(
    presets.some((other) => other.id === preset.id)
      ? presets.map((other) => (other.id === preset.id ? preset : other))
      : [...presets, preset],
  );
  await api.savePreset(preset);
}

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
api.onDictionaryChanged((entries) => useStore.getState().setDictionary(entries));
api.onConnectionChanged((status) => useStore.getState().setConnectionStatus(status));
api.onLogLine((line) => useStore.getState().appendLog(line));
