import { describe, expect, it } from "vitest";
import type { VoiceGroup } from "../api";
import {
  characterName,
  groupsIn,
  loadTestText,
  matchesSearch,
  raceName,
  saveTestText,
  sectionOf,
  titleCase,
  voiceNumber,
} from "./voices";

function group(partial: Partial<VoiceGroup> & { id: string }): VoiceGroup {
  return {
    kind: "pool",
    voices: [],
    primary: `${partial.id}_1`,
    speakers: [],
    next: null,
    ...partial,
  };
}

const groups = [
  group({ id: "hyur_m", race: "hyur", gender: "male" }),
  group({ id: "miqote_f", race: "miqote", gender: "female" }),
  group({ id: "child_m", archetype: "child", gender: "male", borrow: "lalafell_m" }),
  group({ id: "goblin", archetype: "goblin" }),
  group({ id: "yshtola", kind: "named", speakers: ["y'shtola", "master matoya's pupil"] }),
  group({ id: "alphinaud", kind: "named", speakers: ["alphinaud"] }),
];

describe("voice sections", () => {
  it("sorts groups into races, other voices and characters", () => {
    expect(groups.map(sectionOf)).toEqual([
      "races",
      "races",
      "others",
      "others",
      "characters",
      "characters",
    ]);
  });

  it("lists a recording of your own for a speaker among the characters", () => {
    const own = group({ id: "feo ul", kind: "custom", speakers: ["feo ul"] });
    expect(sectionOf(own)).toBe("characters");
    expect(characterName(own.id)).toBe("Feo Ul");
    expect(groupsIn([...groups, own], "characters").map((g) => g.id)).toEqual([
      "alphinaud",
      "feo ul",
      "yshtola",
    ]);
  });

  it("keeps the roster's order for races and lists characters by name", () => {
    expect(groupsIn(groups, "races").map((g) => g.id)).toEqual(["hyur_m", "miqote_f"]);
    expect(groupsIn(groups, "characters").map((g) => g.id)).toEqual(["alphinaud", "yshtola"]);
  });
});

describe("names", () => {
  it("spells races and characters the way the game does", () => {
    expect(raceName("miqote")).toBe("Miqo'te");
    expect(raceName("Au Ra")).toBe("Au Ra");
    expect(raceName("aura")).toBe("Au Ra");
    expect(characterName("yshtola")).toBe("Y'shtola");
    expect(characterName("emet_selch")).toBe("Emet-Selch");
    expect(characterName("haurchefant")).toBe("Haurchefant");
    expect(titleCase("kan_e_senna")).toBe("Kan E Senna");
  });

  it("numbers the voices of a group", () => {
    expect(voiceNumber("hyur_m_2")).toBe(2);
    expect(voiceNumber("emet_selch_1")).toBe(1);
    expect(voiceNumber("narrator")).toBe(1);
  });
});

describe("search", () => {
  it("finds a group by its shown name, its id or a name it speaks for", () => {
    const yshtola = groups[4];
    expect(matchesSearch(yshtola, "Y'shtola", "")).toBe(true);
    expect(matchesSearch(yshtola, "Y'shtola", "y'sh")).toBe(true);
    expect(matchesSearch(yshtola, "Y'shtola", "YSHTOLA")).toBe(true);
    expect(matchesSearch(yshtola, "Y'shtola", "matoya")).toBe(true);
    expect(matchesSearch(yshtola, "Y'shtola", "goblin")).toBe(false);
    expect(matchesSearch(groups[1], "Miqo'te · Female", "female")).toBe(true);
  });
});

describe("the test sentence", () => {
  function storage() {
    const data = new Map<string, string>();
    return {
      getItem: (key: string) => data.get(key) ?? null,
      setItem: (key: string, value: string) => void data.set(key, value),
      removeItem: (key: string) => void data.delete(key),
    };
  }

  it("is the built-in one until the user writes their own", () => {
    const store = storage();
    expect(loadTestText(store)).toBeNull();
    saveTestText(store, "Kupo! A letter for you.");
    expect(loadTestText(store)).toBe("Kupo! A letter for you.");
  });

  it("goes back to the built-in one on reset, or when left empty", () => {
    const store = storage();
    saveTestText(store, "Something else.");
    saveTestText(store, null);
    expect(loadTestText(store)).toBeNull();
    saveTestText(store, "   ");
    expect(loadTestText(store)).toBeNull();
  });

  it("does without storage", () => {
    expect(loadTestText(undefined)).toBeNull();
    expect(() => saveTestText(undefined, "x")).not.toThrow();
    const broken = {
      getItem: () => {
        throw new Error("denied");
      },
    };
    expect(loadTestText(broken)).toBeNull();
  });
});
