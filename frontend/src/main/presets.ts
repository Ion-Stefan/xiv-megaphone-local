import {
  existsSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  unlinkSync,
  writeFileSync,
} from "node:fs";
import { join } from "node:path";
import { app } from "electron";
import type { Preset } from "../shared/types";

const presetsDir = join(app.getPath("userData"), "presets");
const activeFile = join(app.getPath("userData"), "active.json");

export const DEFAULT_PRESET: Preset = {
  id: "default",
  name: "Default",
  speakingRate: 1.25,
  voiceOverrides: {},
};

export function bootstrap() {
  mkdirSync(presetsDir, { recursive: true });

  if (!existsSync(activeFile)) {
    writeFileSync(activeFile, JSON.stringify({ activePresetId: "default" }, null, 2));
  }
}

export function loadPresets(): Preset[] {
  const files = readdirSync(presetsDir).filter((f) => f.endsWith(".json"));
  const filePresets = files.map(
    (f) => JSON.parse(readFileSync(join(presetsDir, f), "utf-8")) as Preset,
  );
  const hasDefault = filePresets.some((p) => p.id === "default");
  if (!hasDefault) {
    return [DEFAULT_PRESET, ...filePresets];
  }
  return filePresets;
}

/** Ids are "default" or made by the app (a UUID); they become file names. */
function isPresetId(id: unknown): id is string {
  return typeof id === "string" && /^[A-Za-z0-9_-]{1,64}$/.test(id);
}

export function savePreset(preset: Preset): void {
  if (!isPresetId(preset?.id)) throw new Error("not a profile id");
  writeFileSync(join(presetsDir, `${preset.id}.json`), JSON.stringify(preset, null, 2));
}

export function deletePreset(id: string): void {
  if (!isPresetId(id)) return;
  const path = join(presetsDir, `${id}.json`);
  if (!existsSync(path)) return;

  const preset = JSON.parse(readFileSync(path, "utf-8")) as Preset;
  if (preset.id === "default") return;

  unlinkSync(path);

  if (getActivePresetId() === id) {
    setActivePresetId("default");
  }
}

export function getActivePresetId(): string {
  if (!existsSync(activeFile)) return "default";
  const data = JSON.parse(readFileSync(activeFile, "utf-8")) as {
    activePresetId: string;
  };
  return data.activePresetId;
}

export function setActivePresetId(id: string): void {
  writeFileSync(activeFile, JSON.stringify({ activePresetId: id }, null, 2));
}
