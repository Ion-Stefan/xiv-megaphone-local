import { describe, expect, it } from "vitest";
import type { PlaybackRequest } from "../../shared/playback";
import { formatSpeed, lineFromRequest, speakerName, withLine, withVoice } from "./lines";

const request = (id: string, text: string, original?: string): PlaybackRequest => ({
  id,
  receivedAt: 1000,
  audioClass: "npc",
  source: "AddonTalk",
  chatType: null,
  original,
  tts: { text, speaker: "alphinaud" },
});

describe("lineFromRequest", () => {
  it("keeps what the game wrote and what was said instead", () => {
    const line = lineFromRequest(request("a", "To Ool-dah!", "To Ul'dah!"));
    expect(line).toMatchObject({
      id: "a",
      written: "To Ul'dah!",
      spoken: "To Ool-dah!",
      speaker: "alphinaud",
    });
  });

  it("has nothing said instead for a line the dictionary left alone", () => {
    const line = lineFromRequest(request("a", "Well met."));
    expect(line.written).toBe("Well met.");
    expect(line.spoken).toBeUndefined();
  });
});

describe("withLine", () => {
  it("puts the newest line first and forgets the oldest", () => {
    let lines = [lineFromRequest(request("a", "one")), lineFromRequest(request("b", "two"))];
    lines = withLine(lines, lineFromRequest(request("c", "three")), 2);
    expect(lines.map((line) => line.id)).toEqual(["c", "a"]);
  });

  it("does not list the same line twice", () => {
    const first = lineFromRequest(request("a", "one"));
    expect(withLine([first], first)).toHaveLength(1);
  });
});

describe("withVoice", () => {
  it("notes the voice a line got", () => {
    const lines = withVoice([lineFromRequest(request("a", "one"))], "a", "alphinaud_1");
    expect(lines[0].voice).toBe("alphinaud_1");
  });

  it("changes nothing when the server did not say", () => {
    const lines = [lineFromRequest(request("a", "one"))];
    expect(withVoice(lines, "a", undefined)).toBe(lines);
  });
});

describe("speakerName", () => {
  it("writes names the way the game shows them", () => {
    expect(speakerName("alphinaud")).toBe("Alphinaud");
    expect(speakerName("ser aymeric de borel")).toBe("Ser Aymeric de Borel");
    expect(speakerName("y'shtola")).toBe("Y'shtola");
    expect(speakerName("chai-nuzz")).toBe("Chai-Nuzz");
    expect(speakerName("varis zos galvus")).toBe("Varis zos Galvus");
    expect(speakerName(undefined)).toBe("");
  });
});

describe("formatSpeed", () => {
  it("writes the speed with two decimals in the language's way", () => {
    expect(formatSpeed(1.25, "en")).toBe("1.25");
    expect(formatSpeed(1, "de")).toBe("1,00");
    expect(formatSpeed(0.5, undefined)).toMatch(/^0[.,]50$/);
  });

  it("falls back to a plain number for a language it does not know", () => {
    expect(formatSpeed(1.5, "not a language")).toBe("1.50");
  });
});
