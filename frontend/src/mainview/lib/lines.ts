import type { CreateStreamRequest } from "../../shared/models";
import type { AudioClass, PlaybackRequest } from "../../shared/playback";

/** A line the game sent to be spoken, as the Home page lists it. */
export interface SpokenLine {
  id: string;
  /** When the game sent it (ms since 1970). */
  at: number;
  audioClass: AudioClass;
  /** The speaker's name as the game gave it (lower case), if it had one. */
  speaker?: string;
  /** What the game wrote. */
  written: string;
  /** What the speech engine was given, when the dictionary changed the line. */
  spoken?: string;
  /** The voice the speech server chose, once it has answered. */
  voice?: string;
  /** Enough to say the line again in the same voice. */
  tts: CreateStreamRequest;
}

/** How many lines the list keeps. */
export const MAX_LINES = 60;

export function lineFromRequest(request: PlaybackRequest): SpokenLine {
  const rewritten = request.original !== undefined && request.original !== request.tts.text;
  return {
    id: request.id,
    at: request.receivedAt,
    audioClass: request.audioClass,
    speaker: request.tts.speaker || undefined,
    written: request.original ?? request.tts.text,
    spoken: rewritten ? request.tts.text : undefined,
    tts: request.tts,
  };
}

/** The list with one more line at its start, cut to `max` lines. */
export function withLine(lines: SpokenLine[], line: SpokenLine, max = MAX_LINES): SpokenLine[] {
  return [line, ...lines.filter((other) => other.id !== line.id)].slice(0, max);
}

export function withVoice(
  lines: SpokenLine[],
  id: string,
  voice: string | undefined,
): SpokenLine[] {
  if (!voice) return lines;
  return lines.map((line) => (line.id === id ? { ...line, voice } : line));
}

/** "ser aymeric de borel" -> "Ser Aymeric de Borel": names come from the game in lower case. */
export function speakerName(speaker: string | undefined): string {
  if (!speaker) return "";
  const small = new Set([
    "de",
    "van",
    "von",
    "of",
    "the",
    "zos",
    "yae",
    "quo",
    "rem",
    "pyr",
    "oen",
    "sas",
    "aan",
    "wir",
    "goe",
    "cen",
    "eir",
    "bas",
    "jen",
    "kir",
    "lux",
    "mal",
    "nan",
    "tol",
    "dus",
  ]);
  return speaker
    .split(" ")
    .map((word, index) => {
      if (index > 0 && small.has(word)) return word;
      // "y'shtola" -> "Y'shtola", "g'raha" -> "G'raha", "chai-nuzz" -> "Chai-Nuzz"
      return word.replace(/(^|[-'\u2019])(\p{L})/gu, (_, lead: string, letter: string) =>
        lead === "'" || lead === "\u2019" ? `${lead}${letter}` : `${lead}${letter.toUpperCase()}`,
      );
    })
    .join(" ");
}

/** A speaking speed the way the language writes numbers: "1.25" or "1,25". */
export function formatSpeed(speed: number, language: string | undefined): string {
  try {
    return new Intl.NumberFormat(language, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(speed);
  } catch {
    return speed.toFixed(2);
  }
}
