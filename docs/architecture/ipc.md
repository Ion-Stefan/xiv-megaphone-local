# IPC Channels

The preload script (`src/preload/index.ts`) exposes typed methods via `contextBridge.exposeInMainWorld` under `window.electronAPI`. All renderer-side listeners return a cleanup function that removes the listener.

## Renderer → Main (invoke/handle)

| Method | Args | Returns | Description |
|--------|------|---------|-------------|
| `getPresets` | — | `Preset[]` | List all saved presets |
| `getPreset` | `id: string` | `Preset \| null` | Get a single preset |
| `savePreset` | `preset: Preset` | `void` | Create or update a preset |
| `deletePreset` | `id: string` | `void` | Delete a preset |
| `getActivePreset` | — | `string` | Get active preset ID |
| `setActivePreset` | `id: string` | `void` | Set active preset |
| `getDictionary` | — | `DictionaryEntry[]` | The words and their spellings |
| `saveDictionary` | `entries: DictionaryEntry[]` | `DictionaryEntry[]` | Store the whole dictionary; answers with the list as stored. Applies from the next line |
| `getPort` | — | `number` | Get WebSocket port |
| `setPort` | `port: number` | `void` | Set WebSocket port |
| `getStartOnStartup` | — | `boolean` | Get auto-start setting |
| `setStartOnStartup` | `enabled: boolean` | `void` | Set auto-start |
| `getI18nState` | — | `I18nState` | Get system, selected, and effective UI languages |
| `setLanguage` | `language: SupportedLanguage \| null` | `I18nState` | Persist or clear the UI language override and update native UI |
| `connect` | — | `void` | Connect to FFXIV plugin |
| `disconnect` | — | `void` | Disconnect from FFXIV plugin |
| `playerReady` | — | `void` | The renderer's playback listeners are registered; the main process connects to the FFXIV plugin |
| `openExternal` | `url: string` | `void` | Open URL in system browser |

## Main → Renderer (push events)

| Event | Payload | Description |
|-------|---------|-------------|
| `onPresetsChanged` | — | Presets were modified on disk |
| `onDictionaryChanged` | `DictionaryEntry[]` | The dictionary was saved |
| `onConnectionChanged` | `ConnectionStatus` | Connection state changed |
| `onLogLine` | `LogLine` | New log entry |
| `createStream` | `PlaybackRequest` | TTS stream request with audio class and metadata |
| `cancelStream` | `CancelScopePayload` | Cancel playback with scope (`"npc"`, `"chat"`, `"flavor"`, `"all"`) |
| `dialogueEvent` | `DialogueEvent` | Dialogue session lifecycle event |

Localization uses the channels `app:get-i18n-state` and `app:set-language`. The renderer receives the effective UI locale before initialization; TTS/game language is metadata in `PlaybackRequest.tts.language`, not an IPC UI-locale setting. See [frontend i18n](../frontend/i18n.md).

## Types

### PlaybackRequest

```typescript
interface PlaybackRequest {
  id: string
  receivedAt: number
  audioClass: "npc" | "chat" | "flavor"
  source: "Chat" | "AddonTalk" | "AddonBattleTalk" | "None"
  chatType: XivChatType | null
  original?: string   // the line as the game wrote it, when the dictionary changed it
  tts: CreateStreamRequest
}
```

### DictionaryEntry

```typescript
interface DictionaryEntry {
  id: string
  word: string        // as the game writes it
  sayAs: string       // what the speech engine is given instead
  wholeWord: boolean  // leave it alone inside a longer word
  matchCase: boolean  // only in exactly this capitalisation
  enabled: boolean
}
```

A preset's id becomes a file name (`presets/<id>.json`), so `savePreset` and
`deletePreset` accept only letters, digits, `_` and `-`.

`CreateStreamRequest.rawPayload` contains the original SeString payload before
TextToTalk normalization. It is preserved for dialogue cache identity, while
`text` contains the normalized payload used to create the TTS request.

### CancelScopePayload

```typescript
interface CancelScopePayload {
  scope: "npc" | "chat" | "flavor" | "all"
}
```

### DialogueEvent

```typescript
interface DialogueEvent {
  eventType: string
  sessionId: string
  source: "Chat" | "AddonTalk" | "AddonBattleTalk" | "None"
  reason: DialogueEventReason
}
```
