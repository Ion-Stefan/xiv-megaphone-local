import { describe, expect, it } from "vitest";
import {
  applyDictionary,
  cleanEntries,
  type DictionaryEntry,
  entriesFromLexicons,
  findEntry,
  linePieces,
  newEntry,
  segmentText,
  sentenceWith,
  splitWords,
} from "./dictionary";

let counter = 0;
const id = () => `id${++counter}`;
const entry = (word: string, sayAs: string, more: Partial<DictionaryEntry> = {}) => ({
  ...newEntry(word, sayAs, id()),
  ...more,
});

describe("applyDictionary", () => {
  it("rewrites a word wherever it stands on its own", () => {
    const entries = [entry("Coerthas", "Ko-er-thass")];
    expect(applyDictionary("Coerthas is cold. Welcome to Coerthas!", entries)).toBe(
      "Ko-er-thass is cold. Welcome to Ko-er-thass!",
    );
  });

  it("ignores capitalisation unless asked to match it", () => {
    expect(applyDictionary("COERTHAS, coerthas", [entry("Coerthas", "X")])).toBe("X, X");
    expect(applyDictionary("FC and fc", [entry("FC", "free company", { matchCase: true })])).toBe(
      "free company and fc",
    );
  });

  it("leaves a word alone inside a longer one, unless whole words are switched off", () => {
    expect(applyDictionary("The serpent and Ser Aymeric", [entry("ser", "sir")])).toBe(
      "The serpent and sir Aymeric",
    );
    expect(applyDictionary("serpent", [entry("ser", "sir", { wholeWord: false })])).toBe("sirpent");
  });

  it("treats a word before a possessive or punctuation as standing on its own", () => {
    const entries = [entry("Y'shtola", "Yish-toh-la")];
    expect(applyDictionary("Y'shtola's staff. (Y'shtola)", entries)).toBe(
      "Yish-toh-la's staff. (Yish-toh-la)",
    );
  });

  it("matches either kind of apostrophe and any spacing between words", () => {
    const entries = [
      entry("Ul'dah", "Ool-dah"),
      entry("Eorzean Alliance", "Ay-or-zee-an Alliance"),
    ];
    expect(applyDictionary("Ul\u2019dah and the Eorzean   Alliance", entries)).toBe(
      "Ool-dah and the Ay-or-zee-an Alliance",
    );
  });

  it("prefers the longer entry where two fit", () => {
    const entries = [entry("Ul'dah", "Ool-dah"), entry("Ul'dah Palace", "the palace")];
    expect(applyDictionary("To Ul'dah Palace, then Ul'dah.", entries)).toBe(
      "To the palace, then Ool-dah.",
    );
  });

  it("does not rewrite what another entry put in", () => {
    const entries = [entry("cat", "dog"), entry("dog", "bird")];
    expect(applyDictionary("cat dog", entries)).toBe("dog bird");
  });

  it("skips entries that are switched off or empty", () => {
    const entries = [entry("Coerthas", "X", { enabled: false }), entry("  ", "Y")];
    expect(applyDictionary("Coerthas", entries)).toBe("Coerthas");
  });

  it("takes characters that mean something in a pattern literally", () => {
    expect(applyDictionary("Cost: 5 gil (approx.)", [entry("(approx.)", "roughly")])).toBe(
      "Cost: 5 gil roughly",
    );
    expect(applyDictionary("a+b", [entry("a+b", "a plus b")])).toBe("a plus b");
  });

  it("handles letters outside English", () => {
    expect(applyDictionary("Für Élise", [entry("élise", "Elise")])).toBe("Für Elise");
    expect(applyDictionary("Überraschung", [entry("über", "X")])).toBe("Überraschung");
  });

  it("returns the line as it is when there is nothing to do", () => {
    expect(applyDictionary("Hello there.", [])).toBe("Hello there.");
    expect(applyDictionary("", [entry("a", "b")])).toBe("");
  });
});

describe("segmentText", () => {
  it("says which stretches are rewritten and by which entry", () => {
    const coerthas = entry("Coerthas", "Ko-er-thass");
    expect(segmentText("In Coerthas now", [coerthas])).toEqual([
      { text: "In " },
      { text: "Coerthas", entry: coerthas },
      { text: " now" },
    ]);
  });

  it("keeps the text as the game wrote it", () => {
    const segments = segmentText("coerthas!", [entry("Coerthas", "X")]);
    expect(segments.map((segment) => segment.text).join("")).toBe("coerthas!");
  });
});

describe("splitWords", () => {
  it("keeps names with apostrophes and hyphens in one piece", () => {
    const words = splitWords("G'raha Tia met Kan-E-Senna, twice.")
      .filter((part) => part.isWord)
      .map((part) => part.text);
    expect(words).toEqual(["G'raha", "Tia", "met", "Kan-E-Senna", "twice"]);
  });

  it("gives back every character", () => {
    const text = "  Well... (yes) — 'tis so!  ";
    expect(
      splitWords(text)
        .map((part) => part.text)
        .join(""),
    ).toBe(text);
  });
});

describe("linePieces", () => {
  it("cuts a line into rewritten stretches and single words, each at its place", () => {
    const pieces = linePieces("To Ul'dah, now!", [entry("Ul'dah", "Ool-dah")]);
    expect(pieces.map((piece) => piece.text)).toEqual(["To", " ", "Ul'dah", ", ", "now", "!"]);
    expect(pieces.map((piece) => piece.at)).toEqual([0, 2, 3, 9, 11, 14]);
    expect(pieces.map((piece) => piece.isWord)).toEqual([true, false, true, false, true, false]);
    expect(pieces[2].entry?.sayAs).toBe("Ool-dah");
    expect(pieces.filter((piece) => piece.entry)).toHaveLength(1);
  });

  it("puts the line back together unchanged", () => {
    const line = "  Pray return to the Waking Sands…  ";
    const pieces = linePieces(line, [entry("Waking Sands", "Way-king Sands")]);
    expect(pieces.map((piece) => piece.text).join("")).toBe(line);
    expect(new Set(pieces.map((piece) => piece.at)).size).toBe(pieces.length);
  });
});

describe("sentenceWith", () => {
  const line =
    "Well met! The road to Coerthas is long, and \u201cthe cold bites.\u201d Will you go?";

  it("picks the sentence the word is in", () => {
    expect(sentenceWith(line, entry("Coerthas", "Koh-er-thas"))).toBe(
      "The road to Coerthas is long, and \u201cthe cold bites.\u201d",
    );
    expect(sentenceWith(line, entry("met", "mett"))).toBe("Well met!");
    expect(sentenceWith(line, entry("go", "goh"))).toBe("Will you go?");
  });

  it("finds the word before it has a spelling, whatever its capitals", () => {
    expect(sentenceWith(line, entry("coerthas", ""))).toContain("Coerthas");
  });

  it("gives the whole line when the word is not in it", () => {
    expect(sentenceWith("  Well met.  ", entry("Ishgard", "Ish-gard"))).toBe("Well met.");
    expect(sentenceWith(line, entry("", ""))).toBe(line);
  });

  it("copes with a line that has no end mark", () => {
    expect(sentenceWith("anyone up for the vault", entry("vault", "vawlt"))).toBe(
      "anyone up for the vault",
    );
  });
});

describe("findEntry", () => {
  it("finds a word whatever its capitalisation or apostrophe", () => {
    const entries = [entry("Y'shtola", "X")];
    expect(findEntry(entries, "y\u2019SHTOLA")?.sayAs).toBe("X");
    expect(findEntry(entries, "Yshtola")).toBeUndefined();
  });
});

describe("cleanEntries", () => {
  it("drops what is not an entry and fills in the usual settings", () => {
    const cleaned = cleanEntries(
      [
        { word: " Coerthas ", sayAs: " Ko " },
        { word: "" },
        null,
        "x",
        { word: "a", id: "k", enabled: false },
      ],
      id,
    );
    expect(cleaned).toHaveLength(2);
    expect(cleaned[0]).toMatchObject({
      word: "Coerthas",
      sayAs: "Ko",
      wholeWord: true,
      matchCase: false,
      enabled: true,
    });
    expect(cleaned[1]).toMatchObject({ id: "k", enabled: false });
  });

  it("makes ids unique and survives anything that is not a list", () => {
    const cleaned = cleanEntries(
      [
        { id: "same", word: "a" },
        { id: "same", word: "b" },
      ],
      id,
    );
    expect(new Set(cleaned.map((e) => e.id)).size).toBe(2);
    expect(cleanEntries({ word: "a" }, id)).toEqual([]);
    expect(cleanEntries(undefined, id)).toEqual([]);
  });
});

describe("entriesFromLexicons", () => {
  it("keeps old preset entries working the way they did", () => {
    const entries = entriesFromLexicons(
      [{ Lechat: "Luh-shah" }, undefined, { Lechat: "other", ser: "sir" }],
      id,
    );
    expect(entries.map((e) => [e.word, e.sayAs])).toEqual([
      ["Lechat", "Luh-shah"],
      ["ser", "sir"],
    ]);
    expect(applyDictionary("Lechat lechat serpent", entries)).toBe("Luh-shah lechat sirpent");
  });
});
