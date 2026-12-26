import { app, type BrowserWindow, ipcMain, shell } from "electron";
import type { SupportedLanguage } from "../shared/i18n/types";
import type { ConnectionStatus } from "../shared/types";
import {
  getPort,
  getStartOnStartup,
  getVolume,
  setLanguage,
  setPort,
  setStartOnStartup,
  setVolume,
} from "./config";
import { loadDictionary, saveDictionary } from "./dictionary";
import { getI18nState, setMainLanguage } from "./i18n";
import {
  deletePreset,
  getActivePresetId,
  loadPresets,
  savePreset,
  setActivePresetId,
} from "./presets";
import type { TtsManager } from "./tts-manager";

let registered = false;

export function registerIpcHandlers(
  getWindow: () => BrowserWindow | null,
  ttsManager: TtsManager,
  reconnect: () => void,
  onLanguageChanged: () => void,
) {
  if (registered) return;
  registered = true;

  ipcMain.handle("getPresets", () => loadPresets());
  ipcMain.handle("savePreset", (_, preset) => {
    savePreset(preset);
    if (preset.id === getActivePresetId()) {
      ttsManager.updatePreset(preset);
    }
    const win = getWindow();
    if (win && !win.isDestroyed()) {
      win.webContents.send("onPresetsChanged", loadPresets());
    }
  });
  ipcMain.handle("deletePreset", (_, id) => {
    deletePreset(id);
    const presets = loadPresets();
    const activeId = getActivePresetId();
    const active = presets.find((p) => p.id === activeId);
    if (active) {
      ttsManager.updatePreset(active);
    }
    const win = getWindow();
    if (win && !win.isDestroyed()) {
      win.webContents.send("onPresetsChanged", loadPresets());
    }
  });
  ipcMain.handle("setActivePreset", (_, id) => {
    setActivePresetId(id);
    const presets = loadPresets();
    const active = presets.find((p) => p.id === id);
    if (active) {
      ttsManager.updatePreset(active);
    }
    const win = getWindow();
    if (win && !win.isDestroyed()) {
      win.webContents.send("onPresetsChanged", loadPresets());
    }
  });
  ipcMain.handle("getActivePreset", () => {
    const id = getActivePresetId();
    const presets = loadPresets();
    if (!presets.some((p) => p.id === id)) {
      setActivePresetId("default");
      return "default";
    }
    return id;
  });
  ipcMain.handle("getDictionary", () => loadDictionary());
  ipcMain.handle("saveDictionary", (_, entries: unknown) => {
    const saved = saveDictionary(entries);
    // Takes effect with the next line from the game, without reconnecting.
    ttsManager.updateDictionary(saved);
    const win = getWindow();
    if (win && !win.isDestroyed()) {
      win.webContents.send("onDictionaryChanged", saved);
    }
    return saved;
  });
  ipcMain.handle("getConnectionState", () => ({
    status: ttsManager.getStatus(),
  }));
  ipcMain.handle("reconnect", async () => {
    reconnect();
  });
  ipcMain.handle("disconnect", () => ttsManager.disconnect());
  ipcMain.handle("getPort", async () => ({ port: await getPort() }));
  ipcMain.handle("setPort", async (_, p) => {
    await setPort(p);
  });
  ipcMain.handle("getStartOnStartup", async () => ({
    enabled: await getStartOnStartup(),
  }));
  ipcMain.handle("setStartOnStartup", async (_, en) => setStartOnStartup(en));
  ipcMain.handle("getVolume", async () => ({ volume: await getVolume() }));
  ipcMain.handle("setVolume", async (_, v) => {
    await setVolume(v);
  });

  // The renderer has its playback listeners in place: connect to the game plugin.
  ipcMain.handle("playerReady", async () => {
    reconnect();
  });

  ipcMain.handle("shellOpenExternal", async (_, url: string) => {
    await shell.openExternal(url);
  });

  ipcMain.handle("app:get-version", () => app.getVersion());
  ipcMain.handle("app:get-i18n-state", () => getI18nState());
  ipcMain.handle("app:set-language", async (_, language: SupportedLanguage | null) => {
    await setLanguage(language);
    const state = await setMainLanguage(language);
    onLanguageChanged();
    return state;
  });
}

export function pushConnectionChanged(
  getWindow: () => BrowserWindow | null,
  status: ConnectionStatus,
) {
  const win = getWindow();
  if (win && !win.isDestroyed()) {
    win.webContents.send("onConnectionChanged", status);
  }
}
