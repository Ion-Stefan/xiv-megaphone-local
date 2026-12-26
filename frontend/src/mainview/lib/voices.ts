import type { VoiceGroup } from "../api";

/** The three lists on the Voices page. */
export type VoiceSection = "races" | "others" | "characters";

export const VOICE_SECTIONS: VoiceSection[] = ["races", "others", "characters"];

/** A voice that belongs to one character: from the roster, or a recording of your own for a speaker. */
export function isCharacter(group: VoiceGroup): boolean {
  return group.kind === "named" || group.kind === "custom";
}

export function sectionOf(group: VoiceGroup): VoiceSection {
  if (isCharacter(group)) return "characters";
  return group.race ? "races" : "others";
}

/** The game's own spelling of the playable races. */
const RACE_NAMES: Record<string, string> = {
  hyur: "Hyur",
  elezen: "Elezen",
  lalafell: "Lalafell",
  miqote: "Miqo'te",
  roegadyn: "Roegadyn",
  aura: "Au Ra",
  viera: "Viera",
  hrothgar: "Hrothgar",
};

/** Characters whose names are not simply their id with a capital letter. */
const CHARACTER_NAMES: Record<string, string> = {
  yshtola: "Y'shtola",
  graha: "G'raha Tia",
  emet_selch: "Emet-Selch",
  wuk_lamat: "Wuk Lamat",
  kan_e_senna: "Kan-E-Senna",
};

export function titleCase(id: string): string {
  return id
    .split(/[_\s]+/)
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

export function raceName(race: string): string {
  return RACE_NAMES[race.toLowerCase().replace(/[^a-z]/g, "")] ?? titleCase(race);
}

export function characterName(id: string): string {
  return CHARACTER_NAMES[id] ?? titleCase(id);
}

/** Groups of one section in the order they are shown; characters alphabetically. */
export function groupsIn(groups: VoiceGroup[], section: VoiceSection): VoiceGroup[] {
  const mine = groups.filter((group) => sectionOf(group) === section);
  if (section === "characters") {
    return [...mine].sort((a, b) => characterName(a.id).localeCompare(characterName(b.id)));
  }
  return mine;
}

/** Whether a group matches what was typed into the search box (its name, id or who it speaks for). */
export function matchesSearch(group: VoiceGroup, name: string, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return [name, group.id, group.race ?? "", group.archetype ?? "", ...group.speakers].some((text) =>
    text.toLowerCase().includes(q),
  );
}

/** Position of a voice within its group: "hyur_m_2" is voice 2. */
export function voiceNumber(voiceId: string): number {
  const match = /_(\d+)$/.exec(voiceId);
  return match ? Number(match[1]) : 1;
}

const TEST_TEXT_KEY = "voices.testText";

/** The user's own test sentence, if they changed it. */
export function loadTestText(storage: Pick<Storage, "getItem"> | undefined): string | null {
  try {
    const saved = storage?.getItem(TEST_TEXT_KEY);
    return saved?.trim() ? saved : null;
  } catch {
    return null;
  }
}

/** Remembers the test sentence; null goes back to the built-in one. */
export function saveTestText(
  storage: Pick<Storage, "setItem" | "removeItem"> | undefined,
  text: string | null,
): void {
  try {
    if (text === null) storage?.removeItem(TEST_TEXT_KEY);
    else storage?.setItem(TEST_TEXT_KEY, text);
  } catch {
    // storage is a convenience; the page works without it
  }
}
