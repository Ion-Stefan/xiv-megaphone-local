/**
 * The dictionary: words the speech engine says wrongly, each with a spelling it says
 * right. A line from the game is rewritten with it before it is sent to be spoken.
 */

export interface DictionaryEntry {
  id: string;
  /** As the game writes it, e.g. "Y'shtola". May be several words. */
  word: string;
  /** What the speech engine is given instead, e.g. "Yish-toh-la". */
  sayAs: string;
  /** Only where it stands on its own, not inside a longer word. */
  wholeWord: boolean;
  /** Only in exactly this capitalisation. */
  matchCase: boolean;
  /** Entries that are switched off stay in the list and change nothing. */
  enabled: boolean;
}

/** A stretch of a line: left as it is, or rewritten by `entry`. */
export interface DictionarySegment {
  text: string;
  entry?: DictionaryEntry;
}

/** What counts as part of a word when deciding whether a match stands on its own. */
const WORD_CHAR = "\\p{L}\\p{N}";

const APOSTROPHES = "['\u2019\u02bc]";

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\/-]/g, "\\$&");
}

/** The pattern for one word: any kind of apostrophe, any run of spaces between its words. */
function wordPattern(word: string): string {
  return word
    .trim()
    .split(/\s+/)
    .map((part) =>
      part
        .split(/['\u2019\u02bc]/)
        .map(escapeRegExp)
        .join(APOSTROPHES),
    )
    .join("\\s+");
}

function usable(entries: readonly DictionaryEntry[]): DictionaryEntry[] {
  // Longer words first, so that "Ul'dah Palace" wins over "Ul'dah" where both fit.
  return entries
    .filter((entry) => entry.enabled && entry.word.trim() !== "")
    .map((entry, index) => ({ entry, index }))
    .sort((a, b) => b.entry.word.trim().length - a.entry.word.trim().length || a.index - b.index)
    .map(({ entry }) => entry);
}

function compile(entries: DictionaryEntry[]): RegExp | null {
  if (entries.length === 0) return null;
  const alternatives = entries.map((entry, index) => {
    const body = wordPattern(entry.word);
    const cased = entry.matchCase ? body : `(?i:${body})`;
    const before = entry.wholeWord ? `(?<![${WORD_CHAR}])` : "";
    const after = entry.wholeWord ? `(?![${WORD_CHAR}])` : "";
    return `(?<e${index}>${before}${cased}${after})`;
  });
  return new RegExp(alternatives.join("|"), "gu");
}

/**
 * Splits a line into the stretches the dictionary leaves alone and the ones it rewrites.
 * The line is read once, so what an entry puts in is never rewritten by another entry.
 */
export function segmentText(
  text: string,
  entries: readonly DictionaryEntry[],
): DictionarySegment[] {
  const active = usable(entries);
  const pattern = compile(active);
  if (!pattern || text === "") return text === "" ? [] : [{ text }];

  const segments: DictionarySegment[] = [];
  let last = 0;
  for (const match of text.matchAll(pattern)) {
    if (match[0] === "") continue;
    const index = active.findIndex((_, i) => match.groups?.[`e${i}`] !== undefined);
    if (index < 0) continue;
    if (match.index > last) segments.push({ text: text.slice(last, match.index) });
    segments.push({ text: match[0], entry: active[index] });
    last = match.index + match[0].length;
  }
  if (last < text.length) segments.push({ text: text.slice(last) });
  return segments;
}

/** The line as the speech engine should be given it. */
export function applyDictionary(text: string, entries: readonly DictionaryEntry[]): string {
  return segmentText(text, entries)
    .map((segment) => (segment.entry ? segment.entry.sayAs : segment.text))
    .join("");
}

/** A word as it can be picked out of a line: letters and digits, joined by apostrophes or hyphens. */
const WORD = /[\p{L}\p{N}]+(?:['\u2019\u02bc-][\p{L}\p{N}]+)*/gu;

/** Splits text into words and what lies between them, in order. */
export function splitWords(text: string): { text: string; isWord: boolean }[] {
  const parts: { text: string; isWord: boolean }[] = [];
  let last = 0;
  for (const match of text.matchAll(WORD)) {
    if (match.index > last) parts.push({ text: text.slice(last, match.index), isWord: false });
    parts.push({ text: match[0], isWord: true });
    last = match.index + match[0].length;
  }
  if (last < text.length) parts.push({ text: text.slice(last), isWord: false });
  return parts;
}

/** A stretch of a line as a page shows it. */
export interface LinePiece {
  /** Where it starts in the line: stable, and unique within the line. */
  at: number;
  text: string;
  /** Set for a stretch the dictionary rewrites. */
  entry?: DictionaryEntry;
  /** A word that can be picked, as opposed to spaces and punctuation. */
  isWord: boolean;
}

/**
 * A line cut up for display: the stretches the dictionary rewrites, and everything
 * else word by word, so that each word can be clicked.
 */
export function linePieces(text: string, entries: DictionaryEntry[]): LinePiece[] {
  const pieces: LinePiece[] = [];
  let at = 0;
  for (const segment of segmentText(text, entries)) {
    if (segment.entry) {
      pieces.push({ at, text: segment.text, entry: segment.entry, isWord: true });
      at += segment.text.length;
      continue;
    }
    for (const part of splitWords(segment.text)) {
      pieces.push({ at, text: part.text, isWord: part.isWord });
      at += part.text.length;
    }
  }
  return pieces;
}

/** A sentence with what closes it: its end mark, closing quotes, and the space after. */
const SENTENCE = /[^.!?\u2026]+(?:[.!?\u2026]+["'\u201d\u2019)\]]*)?\s*|[.!?\u2026]+\s*/gu;

/**
 * The sentence of a line in which an entry's word occurs, for trying a spelling out:
 * enough to hear the word in its place without sitting through the whole speech.
 * The whole line if the word is not in it.
 */
export function sentenceWith(text: string, entry: DictionaryEntry): string {
  const probe = [{ ...entry, sayAs: entry.sayAs || entry.word, enabled: true }];
  for (const [sentence] of text.matchAll(SENTENCE)) {
    if (segmentText(sentence, probe).some((segment) => segment.entry)) return sentence.trim();
  }
  return text.trim();
}

function sameWord(a: string, b: string): boolean {
  const fold = (text: string) =>
    text
      .trim()
      .replace(/['\u2019\u02bc]/g, "'")
      .replace(/\s+/g, " ")
      .toLowerCase();
  return fold(a) === fold(b);
}

/** The entry for a word, whatever its capitalisation or kind of apostrophe. */
export function findEntry(
  entries: readonly DictionaryEntry[],
  word: string,
): DictionaryEntry | undefined {
  return entries.find((entry) => sameWord(entry.word, word));
}

export function newEntry(word: string, sayAs: string, id: string): DictionaryEntry {
  return {
    id,
    word: word.trim(),
    sayAs: sayAs.trim(),
    wholeWord: true,
    matchCase: false,
    enabled: true,
  };
}

/**
 * Makes a list fit to be saved, whatever it was given: entries without a word are dropped,
 * missing switches get their usual setting, ids are made unique.
 */
export function cleanEntries(value: unknown, makeId: () => string): DictionaryEntry[] {
  if (!Array.isArray(value)) return [];
  const seen = new Set<string>();
  const entries: DictionaryEntry[] = [];
  for (const item of value) {
    if (!item || typeof item !== "object") continue;
    const raw = item as Record<string, unknown>;
    const word = typeof raw.word === "string" ? raw.word.trim() : "";
    if (word === "") continue;
    let id = typeof raw.id === "string" && raw.id !== "" ? raw.id : makeId();
    while (seen.has(id)) id = makeId();
    seen.add(id);
    entries.push({
      id,
      word,
      sayAs: typeof raw.sayAs === "string" ? raw.sayAs.trim() : "",
      wholeWord: raw.wholeWord !== false,
      matchCase: raw.matchCase === true,
      enabled: raw.enabled !== false,
    });
  }
  return entries;
}

/**
 * Entries for what presets used to hold as their "lexicon" (word -> replacement). Those
 * were replaced anywhere in a line and only in the exact capitalisation, and stay so.
 */
export function entriesFromLexicons(
  lexicons: readonly (Record<string, string> | undefined)[],
  makeId: () => string,
): DictionaryEntry[] {
  const entries: DictionaryEntry[] = [];
  for (const lexicon of lexicons) {
    for (const [word, sayAs] of Object.entries(lexicon ?? {})) {
      if (word.trim() === "" || entries.some((entry) => entry.word === word)) continue;
      entries.push({ id: makeId(), word, sayAs, wholeWord: false, matchCase: true, enabled: true });
    }
  }
  return entries;
}
