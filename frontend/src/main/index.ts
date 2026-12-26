import { join } from "node:path";
import { app, BrowserWindow, Menu, nativeImage, Tray } from "electron";
import SquirrelStartup from "electron-squirrel-startup";
import appIcon from "../../art-assets/logo-256.png?asset";
import type { ConnectionStatus } from "../shared/types";
import { getStartOnStartup, setStartOnStartup } from "./config";
import { initializeMainI18n, translate } from "./i18n";
import { pushConnectionChanged, registerIpcHandlers } from "./ipc";
import { initLogger } from "./logger";
import { bootstrap } from "./presets";
import { TtsManager } from "./tts-manager";
import { getNativeImage } from "./utils/resources";

const gotLock = app.requestSingleInstanceLock();

if (!gotLock) {
  app.quit();
}

if (SquirrelStartup) {
  process.exit(0);
}

let mainWindow: BrowserWindow | null = null;
let tray: Tray | null = null;
let ttsManager: TtsManager | null = null;
let isQuitting = false;

app.on("second-instance", () => {
  // Starting the app again brings the running one forward.
  openMainWindow();
});

function getWindow() {
  return mainWindow;
}

function createMainWindow() {
  mainWindow = new BrowserWindow({
    title: translate("app.windowTitle"),
    width: 1280,
    height: 720,
    x: 150,
    y: 150,
    show: false,
    icon: nativeImage.createFromPath(appIcon),
    webPreferences: {
      preload: join(__dirname, "../preload/index.js"),
      contextIsolation: true,
      nodeIntegration: false,
      autoplayPolicy: "no-user-gesture-required",
    },
  });

  if (!app.isPackaged && process.env.ELECTRON_RENDERER_URL) {
    mainWindow.loadURL(process.env.ELECTRON_RENDERER_URL);
  } else {
    mainWindow.loadFile(join(__dirname, "../renderer/index.html"));
  }

  mainWindow.on("close", (e) => {
    if (isQuitting) {
      mainWindow = null;
    } else {
      e.preventDefault();
      mainWindow?.hide();
    }
  });

  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

function createTray() {
  const initialStatus: ConnectionStatus = "disconnected";
  tray = new Tray(getTrayImage(initialStatus));
  tray.setContextMenu(buildTrayMenu(initialStatus));
  tray.setToolTip(translate("app.trayTooltip"));
  tray.on("click", () => openMainWindow());
}

function getTrayImage(status: ConnectionStatus) {
  return getNativeImage(status === "connected" ? "connected.ico" : "disconnected.ico");
}

function buildTrayMenu(status: ConnectionStatus) {
  return Menu.buildFromTemplate([
    { label: translate("app.openWindow"), click: () => openMainWindow() },
    { type: "separator" },
    {
      label: translate("settings.disconnect"),
      enabled: status === "connected",
      click: () => ttsManager?.disconnect(),
    },
    {
      label: translate("settings.reconnect"),
      enabled: status === "disconnected",
      click: () => reconnect(),
    },
    { type: "separator" },
    {
      label: translate("common.exit"),
      click: () => {
        isQuitting = true;
        app.quit();
      },
    },
  ]);
}

function refreshNativeUi() {
  mainWindow?.setTitle(translate("app.windowTitle"));
  if (tray) {
    tray.setContextMenu(buildTrayMenu(ttsManager?.getStatus() ?? "disconnected"));
    tray.setToolTip(translate("app.trayTooltip"));
  }
}

function createTtsManager(): TtsManager {
  ttsManager = new TtsManager((status) => {
    if (tray) {
      tray.setImage(getNativeImage(status === "connected" ? "connected.ico" : "disconnected.ico"));
      tray.setContextMenu(buildTrayMenu(status));
    }
    pushConnectionChanged(getWindow, status);
  });
  return ttsManager;
}

function openMainWindow() {
  if (mainWindow) {
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.show();
    mainWindow.focus();
  } else {
    createMainWindow();
  }
}

async function reconnect() {
  const { getPort } = await import("./config");
  const { loadPresets, getActivePresetId } = await import("./presets");
  const { loadDictionary } = await import("./dictionary");
  const port = await getPort();
  const presets = loadPresets();
  const activeId = getActivePresetId();
  const active = presets.find((p) => p.id === activeId) ?? presets.find((p) => p.id === "default");
  if (!active) {
    console.warn("Reconnect skipped: no presets available.");
    return;
  }
  ttsManager?.connect({ port, preset: active, dictionary: loadDictionary() });
}

app.whenReady().then(async () => {
  await initializeMainI18n();
  bootstrap();

  initLogger(getWindow);
  console.log("xiv-megaphone started");

  const startOnStartup = await getStartOnStartup();
  await setStartOnStartup(startOnStartup);

  const manager = createTtsManager();
  registerIpcHandlers(getWindow, manager, reconnect, refreshNativeUi);

  createMainWindow();
  // The renderer asks for the game connection as soon as its player is mounted
  // ("playerReady"), which can be before the window is ready to show: the
  // manager must know where to send lines from the start.
  if (mainWindow) manager.setWebContents(mainWindow.webContents);

  mainWindow?.on("ready-to-show", () => {
    createTray();
  });
});

app.on("before-quit", () => {
  isQuitting = true;
});

app.on("window-all-closed", () => {
  // Prevent app from quitting when all windows are closed
});
