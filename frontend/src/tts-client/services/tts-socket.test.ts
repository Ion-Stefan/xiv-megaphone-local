import type { WebContents } from "electron";
import { describe, expect, it, vi } from "vitest";
import type WebSocket from "ws";
import type { PlaybackRequest } from "../../shared/playback";

// The socket itself is not under test here: it never connects.
vi.mock("ws", () => ({
  default: vi.fn(function FakeWebSocket() {
    return { on: vi.fn(), close: vi.fn(), removeAllListeners: vi.fn() };
  }),
}));

import { TtsSocket } from "./tts-socket";

function socketWith(voiceOverrides: Record<string, string> = {}) {
  const sent: Array<[string, unknown]> = [];
  const webContents = {
    isDestroyed: () => false,
    send: (channel: string, payload: unknown) => sent.push([channel, payload]),
  } as unknown as WebContents;
  const socket = new TtsSocket({
    port: 57575,
    preset: { id: "p", name: "Default", speakingRate: 1.25, voiceOverrides },
    webContents,
  });
  const receive = (message: object) =>
    (socket as unknown as { _onMessage(data: WebSocket.Data): void })._onMessage(
      JSON.stringify(message),
    );
  return { sent, receive };
}

/** What TextToTalk sends for a line of party chat (its Websocket backend). */
const partyChat = {
  Type: "Say",
  Speaker: "Mina Kupopo",
  SpeakerWorld: "Twintania",
  NpcId: null,
  ModelCharaId: null,
  Race: "Lalafell",
  Gender: "Female",
  BodyType: "Adult",
  Payload: "pull in 10, big cooldowns ready?",
  PayloadTemplate: "pull in 10, big cooldowns ready?",
  Voice: { Name: "Female" },
  StuttersRemoved: false,
  Source: "Chat",
  ChatType: 14,
  Language: "English",
  Volume: 1,
};

describe("TtsSocket", () => {
  it("speaks party chat as a chat line in the member's own voice", () => {
    const { sent, receive } = socketWith();
    receive(partyChat);

    expect(sent).toHaveLength(1);
    const [channel, payload] = sent[0];
    const request = payload as PlaybackRequest;
    expect(channel).toBe("createStream");
    expect(request.audioClass).toBe("chat");
    expect(request.chatType).toBe(14);
    expect(request.tts).toMatchObject({
      text: "pull in 10, big cooldowns ready?",
      speaker: "mina kupopo",
      source: "Chat",
      race: "lalafell",
      gender: "female",
      bodyType: "adult",
      speakerWorld: "Twintania",
    });
  });

  it("speaks cross-world party and other chat channels the plugin sends too", () => {
    const { sent, receive } = socketWith();
    receive({ ...partyChat, ChatType: 32 });
    receive({ ...partyChat, ChatType: 10, Race: "Unknown", Gender: null, Voice: null });

    expect(sent.map(([, p]) => (p as PlaybackRequest).audioClass)).toEqual(["chat", "chat"]);
    // a member the game could not look up has no race or gender: the server picks by name
    expect((sent[1][1] as PlaybackRequest).tts.race).toBeUndefined();
    expect((sent[1][1] as PlaybackRequest).tts.gender).toBeUndefined();
  });

  it("keeps treating dialogue windows as NPC lines", () => {
    const { sent, receive } = socketWith();
    receive({ ...partyChat, Speaker: "Minfilia", Source: "AddonTalk", ChatType: 61 });
    expect((sent[0][1] as PlaybackRequest).audioClass).toBe("npc");
  });

  it("passes a preset's voice choice for a party member along", () => {
    const { sent, receive } = socketWith({ "mina kupopo": "moogle_1" });
    receive(partyChat);
    expect((sent[0][1] as PlaybackRequest).tts.voiceOverrides).toEqual({
      "mina kupopo": "moogle_1",
    });
  });
});
