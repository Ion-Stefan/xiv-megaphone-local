import type { DictionaryEntry } from "../shared/dictionary";
import type { I18nState, SupportedLanguage } from "../shared/i18n/types";
import type { CancelScopePayload, DialogueEvent, PlaybackRequest } from "../shared/playback";
import type { ConnectionStatus, LogLine, Preset } from "../shared/types";

declare global {
  interface Window {
    electronAPI: {
      getPresets(): Promise<Preset[]>;
      savePreset(preset: Preset): Promise<void>;
      deletePreset(id: string): Promise<void>;
      setActivePreset(id: string): Promise<void>;
      getActivePreset(): Promise<string>;
      getConnectionState(): Promise<{ status: ConnectionStatus }>;
      reconnect(): Promise<void>;
      disconnect(): Promise<void>;
      getPort(): Promise<{ port: number }>;
      setPort(port: number): Promise<void>;
      getStartOnStartup(): Promise<{ enabled: boolean }>;
      setStartOnStartup(enabled: boolean): Promise<void>;
      getVolume(): Promise<{ volume: number }>;
      setVolume(volume: number): Promise<void>;
      getDictionary(): Promise<DictionaryEntry[]>;
      /** Saves the whole list; resolves with it as it was stored. Applies from the next line on. */
      saveDictionary(entries: DictionaryEntry[]): Promise<DictionaryEntry[]>;
      onDictionaryChanged(cb: (entries: DictionaryEntry[]) => void): () => void;
      onPresetsChanged(cb: (presets: Preset[]) => void): () => void;
      onConnectionChanged(cb: (status: ConnectionStatus) => void): () => void;
      onLogLine(cb: (line: LogLine) => void): () => void;
      createStream(cb: (payload: PlaybackRequest) => void): () => void;
      cancelStream(cb: (payload: CancelScopePayload) => void): () => void;
      dialogueEvent(cb: (event: DialogueEvent) => void): () => void;
      /** Tells the main process the renderer can receive lines, so it may connect to the game plugin. */
      playerReady(): Promise<void>;
      getVersion(): Promise<string>;
      shellOpenExternal(url: string): Promise<void>;
      getI18nState(): Promise<I18nState>;
      setLanguage(language: SupportedLanguage | null): Promise<I18nState>;
    };
  }
}
