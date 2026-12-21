export interface CreateStreamRequest {
  text: string;
  /** Original SeString before TextToTalk normalization. */
  rawPayload?: string;
  speaker?: string;
  source?: "Chat" | "AddonTalk" | "AddonBattleTalk" | "None";
  audioClass?: "npc" | "chat" | "flavor";
  language?: string;
  chatType?: number;
  speakerWorld?: string;
  modelCharaId?: number;
  gender?: string;
  race?: string;
  /** "Adult", "Child" or "Elderly", as TextToTalk reports it. Picks child and elder voices. */
  bodyType?: string;
  voiceOverrides?: Record<string, string>;
  /** Speak in exactly this voice (e.g. "hyur_m_2"), whoever the speaker is. Used by the Voices page. */
  voice?: string;
  volume?: number;
  /** Speed of speech, 1 = the voice's natural pace. The speech server speaks faster or slower itself. */
  speakingRate?: number;
}
