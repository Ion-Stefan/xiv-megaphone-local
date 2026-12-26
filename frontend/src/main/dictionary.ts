import { randomUUID } from "node:crypto";
import { existsSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { app } from "electron";
import { cleanEntries, type DictionaryEntry, entriesFromLexicons } from "../shared/dictionary";
import { getActivePresetId, loadPresets } from "./presets";

/**
 * The dictionary is one list for the whole app, kept in `dictionary.json` beside the
 * presets. Before it existed each preset had a "lexicon" of its own; those are
 * gathered into the list the first time it is read.
 */

const dictionaryFile = join(app.getPath("userData"), "dictionary.json");

let entries: DictionaryEntry[] | null = null;

function fromPresets(): DictionaryEntry[] {
  try {
    const active = getActivePresetId();
    const presets = [...loadPresets()].sort(
      (a, b) => Number(b.id === active) - Number(a.id === active),
    );
    return entriesFromLexicons(
      presets.map((preset) => preset.lexicon),
      randomUUID,
    );
  } catch (error) {
    console.warn("Could not read the presets' old dictionaries:", error);
    return [];
  }
}

function write(list: DictionaryEntry[]): void {
  const tmp = `${dictionaryFile}.tmp`;
  writeFileSync(tmp, JSON.stringify({ entries: list }, null, 2));
  renameSync(tmp, dictionaryFile);
}

export function loadDictionary(): DictionaryEntry[] {
  if (entries) return entries;
  if (existsSync(dictionaryFile)) {
    try {
      const data = JSON.parse(readFileSync(dictionaryFile, "utf-8")) as { entries?: unknown };
      entries = cleanEntries(data?.entries, randomUUID);
      return entries;
    } catch (error) {
      // An unreadable file is kept aside instead of being overwritten by an empty list.
      console.error("The dictionary file could not be read:", error);
      try {
        renameSync(dictionaryFile, `${dictionaryFile}.unreadable`);
      } catch {
        // nothing more to do; start with an empty list
      }
      entries = [];
      return entries;
    }
  }
  entries = fromPresets();
  if (entries.length > 0) write(entries);
  return entries;
}

export function saveDictionary(list: unknown): DictionaryEntry[] {
  entries = cleanEntries(list, randomUUID);
  write(entries);
  return entries;
}
