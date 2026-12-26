import { useQuery } from "@tanstack/react-query";
import { useCallback } from "react";
import { useTranslation } from "react-i18next";
import { getVoices, type VoiceCatalog, type VoiceGroup } from "../api";
import { characterName, isCharacter, raceName, titleCase, voiceNumber } from "./voices";

const TYPES = [
  "child",
  "elder",
  "moogle",
  "beastman",
  "sprite",
  "goblin",
  "dragon",
  "construct",
  "imperial",
  "villain",
  "pirate",
  "narrator",
] as const;

/** The voices of the speech server, for pages that only need to name or pick them. */
export function useVoiceCatalog() {
  return useQuery({
    queryKey: ["voices"],
    queryFn: getVoices,
    staleTime: 30_000,
    retry: false,
  });
}

/** Names for voice groups and single voices in the app's language. */
export function useVoiceNames() {
  const { t } = useTranslation();

  const groupName = useCallback(
    (group: VoiceGroup): string => {
      if (isCharacter(group)) return characterName(group.id);
      const type = TYPES.find((known) => known === group.archetype);
      const base = group.race
        ? raceName(group.race)
        : type
          ? t(`voices.types.${type}`)
          : titleCase(group.archetype ?? group.id);
      const gender =
        group.gender === "male"
          ? t("voices.male")
          : group.gender === "female"
            ? t("voices.female")
            : null;
      return gender ? `${base} · ${gender}` : base;
    },
    [t],
  );

  /** "Hyur · Male · Voice 2", "Alphinaud"; the bare id for a voice the server does not list. */
  const voiceName = useCallback(
    (catalog: VoiceCatalog | undefined, voiceId: string): string => {
      const group = catalog?.groups.find((g) => g.voices.some((voice) => voice.id === voiceId));
      if (!group) return voiceId;
      const name = groupName(group);
      return group.voices.length > 1
        ? `${name} · ${t("voices.voiceNumber", { number: voiceNumber(voiceId) })}`
        : name;
    },
    [groupName, t],
  );

  return { groupName, voiceName };
}

/** The voice test lines are spoken in when nothing else decides: the first of the default group. */
export function defaultVoice(catalog: VoiceCatalog | undefined): string | undefined {
  const group = catalog?.groups.find((g) => g.id === catalog.default) ?? catalog?.groups[0];
  return group?.primary ?? group?.voices[0]?.id;
}

const TEST_VOICE_KEY = "dictionary.testVoice";

export function loadTestVoice(storage: Pick<Storage, "getItem"> | undefined): string | null {
  try {
    return storage?.getItem(TEST_VOICE_KEY) || null;
  } catch {
    return null;
  }
}

export function saveTestVoice(storage: Pick<Storage, "setItem"> | undefined, voice: string): void {
  try {
    storage?.setItem(TEST_VOICE_KEY, voice);
  } catch {
    // a convenience only
  }
}
