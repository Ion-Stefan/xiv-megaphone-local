# State Management

Three tools manage different kinds of state:

## Zustand (Client State)

`src/mainview/store.ts` — global app state:

```typescript
interface AppStore {
  presets: Preset[]
  activePresetId: string
  connectionStatus: ConnectionStatus  // "disconnected" | "connecting" | "connected"
  port: number
  startOnStartup: boolean
  logs: LogLine[]
  volume: number
  muted: boolean
  dictionary: DictionaryEntry[]       // the words and their spellings
  lines: SpokenLine[]                 // the last 60 lines the game sent, newest first
}
```

Setters are available for each field. The store is initialized in `App.tsx` via `useEffect` calling IPC methods (`getPresets`, `getActivePreset`, `getDictionary`, etc.). IPC listeners in `src/lib/ipc.ts` update the store reactively when the main process pushes changes.

A preset is called a **profile** in the UI. `activePreset(state)` gives the one in use, falling back to "Default". Two helpers in `lib/ipc.ts` write through the store so that the UI changes at once: `updatePreset(preset)` and `saveDictionary(entries)`; the main process answers with what it stored.

`lines` is filled by `AudioPlayer`: `addLine` when the main process sends a line (`lineFromRequest` keeps what the game wrote and, if the dictionary changed it, what was spoken instead), and `setLineVoice` once the speech server has said which voice it chose. The list lives only as long as the window; nothing is written to disk.

UI localization is not stored in Zustand. The main process owns the effective `I18nState`; the renderer initializes i18next from `getI18nState`, and `LanguageSelector` changes i18next directly before persisting through `app:set-language`. See [Internationalization](i18n.md).

## TanStack React Query (Server State)

The only remote state is the speech server on this computer:

| Query | Hook | Refresh |
|-------|------|---------|
| Speech engine status | `useBackendHealth` | Every 2 s until the engine is ready, then every 10 s |
| The voices (`GET /voices`) | `useVoiceCatalog` (`lib/voice-names.ts`); the Voices page has its own query on the same key | Kept for 30 s; the Voices page refetches every 5 s while an upload waits for its full-quality version |

## Local form state

There is no form library. The pages are small forms that save as they go (a slider
released, a switch flipped, a name field left), each with plain `useState`. A few
things that are only a convenience are kept in `localStorage`: the test sentence of
the Voices page and the test voice of the Dictionary page.
