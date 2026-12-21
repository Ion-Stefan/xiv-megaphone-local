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
}
```

Setters are available for each field. The store is initialized in `App.tsx` via `useEffect` calling IPC methods (`getPresets`, `getActivePreset`, etc.). IPC listeners in `src/lib/ipc.ts` update the store reactively when the main process pushes changes.

UI localization is not stored in Zustand. The main process owns the effective `I18nState`; the renderer initializes i18next from `getI18nState`, and `LanguageSelector` changes i18next directly before persisting through `app:set-language`. See [Internationalization](i18n.md).

## TanStack React Query (Server State)

The only remote state is the speech server on this computer:

| Query | Hook | Refresh |
|-------|------|---------|
| Speech engine status | `useBackendHealth` | Every 2 s until the engine is ready, then every 10 s |

## React Hook Form (Form State)

Used in `PresetForm` for preset editing:
- **GeneralTab**: Name, speaking rate (0.5x – 1.5x). The rate is sent to the speech server with every line (`speakingRate`), which speaks faster or slower itself.
- **VoiceOverridesTab**: Dynamic list via `useFieldArray`
- **LexiconTab**: Dynamic list via `useFieldArray`

Zod schemas validate form data before submission.
