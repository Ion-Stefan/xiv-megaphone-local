# TTS Streaming

## Client Flow

```
FFXIV Plugin (TextToTalk)
    │
    │ WebSocket
    ▼
Main Process (TtsSocket → PlaybackIpc)
    │
    │ IPC (createStream / dialogueEvent / cancelStream)
    ▼
Renderer (AudioPlayer)
    │
    └─ AudioScheduler (classification, queuing, interruption)
         │
          ├─ npc → StreamPlayer (replacement)
          ├─ chat → StreamPlayer (FIFO + interruption + resume)
          └─ flavor → StreamPlayer[n] (concurrent pool + eviction)
```

## Step-by-Step

1. **FFXIV plugin** sends `IpcMessage` with type `"Say"` (dialogue line), `"Cancel"` (stop NPC playback), or `"Event"` (session lifecycle) over WebSocket
2. **Main process** `TtsSocket` receives the message:
   - `"Say"` → classifies game-world speech (`AddonTalk`, `AddonBattleTalk`, and `ChatType.NPCDialogue`/`NPCDialogueAnnouncements`) as `npc`; other `Chat` messages as `chat`; unsupported sources are dropped. It rewrites `Payload` with the [dictionary](tts-client.md#the-dictionary) (keeping the game's wording in `PlaybackRequest.original` when that changed something), preserves `RawPayload` for cache identity, and forwards a `PlaybackRequest` via `PlaybackIpc.createStream()`. The IPC `Language` value is preserved in the TTS request.
   - `"Cancel"` → sends `CancelScopePayload` with `{ scope: "npc" }` via `PlaybackIpc.cancel()`; plugin cancellation never stops chat or flavor
    - `"Event"` → validates and forwards via `PlaybackIpc.sendDialogueEvent()`; the renderer uses `EventType` (`NpcDialogueSessionStarted` or `NpcDialogueSessionEnded`) as the session lifecycle discriminator and does not infer lifecycle from numeric `EventReason` values
3. **Renderer** `AudioPlayer` component receives the IPC events, notes each line for the Home page's **Last spoken** list, and forwards them to `AudioScheduler`
4. **AudioScheduler** applies class-specific policies:
    - **npc**: replaces any active NPC playback immediately, cancels active flavor, suppresses incoming flavor while active, and interrupts chat if active
   - **chat**: maintains a FIFO queue; active chat is interrupted during NPC dialogue sessions and resumed when the session ends; respects queue size (10) and age (30s) limits with up to 3 resume attempts
    - **flavor**: maintains a concurrent pool (default 3) using the oldest-first eviction strategy when at capacity; flavor is discarded during NPC playback or dialogue sessions
   - Dialogue session events (`NpcDialogueSessionStarted` and `NpcDialogueSessionEnded`) control chat suppression during NPC interactions
5. **StreamPlayer** handles the actual audio lifecycle:
   - `POST /tts/stream` with the line, its speaker metadata (`speaker`, `race`, `gender`, `bodyType`, …), the active preset's voice overrides and `speakingRate`. The server starts synthesising at once and answers with `{ streamId, gain, sampleRate, voice }`; the player passes that answer on (`onAccepted`), which is how the Home page knows the voice of each line.
   - `GET /tts/stream/{id}?format=pcm` and reads raw 16-bit mono PCM via `ReadableStreamDefaultReader` while the server is still generating
   - Copies each piece into an `AudioBuffer` and schedules it on a shared `AudioContext` (44.1 kHz, created once at startup and kept running), exactly at the end of the piece before it. The first piece is scheduled as soon as 20 ms of audio has arrived, 10 ms ahead of the context clock; later pieces are gathered into 80 ms buffers.
   - A per-line `GainNode` applies the line's gain, the app volume and mute, and follows changes while the line plays
   - Speed is not changed in the player: the speech server speaks faster or slower itself (`speakingRate`), so pitch is unaffected
   - Includes stale-generation protection: old `play()` calls are ignored after a replacement

## Audio Classes

| Class | Policy | Concurrency | Interruption |
|-------|--------|-------------|-------------|
| `npc` | Replacement | 1 | Replaces old NPC; interrupts chat |
| `chat` | FIFO queue | 1 | Interrupted during dialogue; auto-resumed |
| `flavor` | Pool + eviction | Pool size (3) | Oldest evicted when pool full |

Classification currently has no approved flavor source. Optional auditory texture should be added explicitly rather than treating unknown sources as flavor.

## Dialogue Session Events

| Event type | Action |
|--------|--------|
| `NpcDialogueSessionStarted` | Start dialogue session, interrupt active chat |
| `NpcDialogueSessionEnded` | End session, resume interrupted chat |

## Scoped Cancellation

The `cancel()` API supports scope filtering: `"npc"`, `"chat"`, `"flavor"`, or `"all"`. WebSocket plugin `Cancel` messages use only the `"npc"` scope. Chat and flavor scopes remain available to internal callers, while renderer teardown may use `"all"`. Cancelling chat also clears the queue and interrupted job. Cancelling flavor evicts all active slots. NPC startup independently cancels active flavor as part of its priority policy.

## Stale Playback Protection

Each `StreamPlayer.play()` call increments a generation counter (`gen`). Async callbacks check `gen !== this.gen` before acting, preventing stale completions from cleaning up a replaced playback. The scheduler additionally checks `playback.jobId` and playback object identity in completion watchers.

## Stream Lifecycle

- **Start**: `StreamPlayer` creates the stream on the speech server and opens the PCM response.
- **Stream**: PCM is read incrementally and scheduled as `AudioBufferSourceNode`s back to back. A chunk boundary inside a sample is carried over to the next chunk. If the stream ever falls behind playback, scheduling restarts just ahead of the context clock.
- **Completion**: at reader EOF the remaining bytes are scheduled; playback completes when the last buffer source emits `ended` (a timer covers a context that was closed meanwhile).
- **Cancel**: `AbortController` aborts the HTTP fetch; every scheduled source is stopped and disconnected at once. The shared `AudioContext` stays open.
- **Error**: On failure, resolves as `{ kind: "errored", error }` or `{ kind: "cancelled" }` for AbortError
- **Timing**: with `VITE_DEBUG=true` each line logs `[tts-timing]` — time from receiving the line to the server accepting it, to the first audio bytes, and to the first sample being queued for the audio device.
