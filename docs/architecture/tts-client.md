# TTS Client Library

Located at `src/tts-client/`, this is a self-contained WebSocket client library that runs in the Electron main process.

## Architecture

```
SocketManager (abstract)
    └─ TtsSocket
        └─ uses PlaybackIpc
```

## Classes

### SocketManager

Abstract class managing WebSocket lifecycle:
- Connects to `ws://localhost:{port}/Messages`
- Auto-reconnect on disconnect (5-second interval)
- Handles open/close/error events

### TtsSocket

Extends `SocketManager`. Parses incoming JSON messages as `IpcMessage` objects:

- `"Say"` — dialogue line with speaker name, text, and metadata. Classified by `Source`:
  - `AddonTalk` and `AddonBattleTalk` → `npc`
  - `Chat` → `chat`, except `ChatType.NPCDialogue` and `ChatType.NPCDialogueAnnouncements`, which → `npc`
  - unsupported sources → discarded
  - Unknown sources are discarded
- `"Cancel"` — stop NPC playback only (`{ scope: "npc" }`); chat and flavor are unaffected
- `"Event"` — session lifecycle event (validated before forwarding)

Rewrites each `"Say"` line with the dictionary before forwarding it, and keeps the line as the game wrote it in `PlaybackRequest.original` when the two differ. Generates unique request IDs and `receivedAt` timestamps for each request.

### The dictionary

`src/shared/dictionary.ts` holds the rules, shared by the main process (which applies them) and the renderer (which shows them):

- One list for the whole app, not per preset: `{ id, word, sayAs, wholeWord, matchCase, enabled }`.
- A line is read **once**, with one regular expression built from all entries, longest word first. What one entry puts in is therefore never rewritten by another, and "Ul'dah Palace" wins over "Ul'dah" where both fit.
- By default a word is matched whatever its capitals and only as a whole word (letters and digits of any script count as part of a word). Straight, curly and modifier apostrophes are the same, and one space in an entry matches any run of whitespace.
- `segmentText()` gives the stretches of a line with the entry that rewrites each; `applyDictionary()` joins them into what the speech engine gets; `linePieces()` cuts a line into clickable words for the Home page.

`src/main/dictionary.ts` stores it as `dictionary.json` in the app's user data folder (written to a temporary file first, then renamed). When the file does not exist yet, the `lexicon` lists of the presets of earlier versions are taken over once, as entries that match exactly as before (any position, exact capitals). A file that cannot be read is kept aside as `dictionary.json.unreadable` instead of being overwritten.

`TtsManager.updateDictionary()` hands a saved dictionary to the open socket, so a change applies from the next line without reconnecting.

### PlaybackIpc

Sends stream requests, cancellation scopes, and dialogue events to the renderer via IPC:

- `createStream(request: PlaybackRequest)` → sends `"createStream"` IPC event
- `cancel(payload: CancelScopePayload)` → sends `"cancelStream"` IPC event
- `sendDialogueEvent(event: DialogueEvent)` → sends `"dialogueEvent"` IPC event

All methods guard against destroyed WebContents to prevent errors during shutdown.

## Models

### IpcMessage

```typescript
interface IpcMessage {
   type: "Say" | "Cancel" | "Event"
  Source?: "AddonTalk" | "Chat" | "AddonBattleTalk" | string
  Speaker?: string
  Payload?: string
  Voice?: { Name: string }
  Race?: string
  ChatType?: XivChatType
  Volume?: number
  EventType?: string
  SessionId?: string
  Reason?: DialogueEventReason
}
```

### PlaybackRequest

```typescript
interface PlaybackRequest {
  id: string
  receivedAt: number
  audioClass: "npc" | "chat" | "flavor"
  source: TextSource
  chatType: XivChatType | null
  tts: CreateStreamRequest
}
```

`CreateStreamRequest` preserves both the raw addon `source` (`Chat`, `AddonTalk`, or
`AddonBattleTalk`) and its normalized `audioClass` (`chat`, `npc`, or `flavor`) for
stream processing. Its optional `rawPayload` contains the original SeString before
TextToTalk normalization; `text` contains the normalized dialogue text.

### DialogueEvent

```typescript
interface DialogueEvent {
   eventType: `NpcDialogueSessionStarted` | `NpcDialogueSessionEnded`
  sessionId: string
  source: TextSource
  reason: DialogueEventReason
}
```

`EventType` is the authoritative dialogue-session lifecycle discriminator. `EventReason` is preserved from the plugin message but is not used to determine whether the session is active.

DialogueEventReason: `TextReceived` | `AddonShown` | `DialogueContextStarted` | `DialogueContextEnded` | `TerritoryChanged` | `LoggedOut` | `PluginStopped`

### CancelScopePayload

```typescript
interface CancelScopePayload {
  scope: "npc" | "chat" | "flavor" | "all"
}
```
