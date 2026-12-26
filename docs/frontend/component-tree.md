# Component Tree

## Routing

Hash-based routing with React Router 7. There is no sign-in; every route is available at once.

| Route | Page |
|-------|------|
| `/` | App (layout) |
| `/` (index) | HomePage |
| `/voices` | VoicesPage |
| `/dictionary` | DictionaryPage |
| `/settings` | SettingsPage |
| `/logs` | LogsPage (only with `VITE_DEBUG=true`) |

## Component Hierarchy

```
<StrictMode>
  <I18nextProvider>
    <RouterProvider>                        ← HashRouter
      <App>                                 ← / (root layout)
        <QueryClientProvider>               ← TanStack React Query
          <TooltipProvider>
            <AudioPlayer />                 ← No DOM: Web Audio playback of the speech stream
            <Sidebar />                     ← Nav + volume + game and speech engine status
            <Outlet>
              <HomePage>                    ← / (index)
                <StatusPanel /> ×2          ← Game link, speech engine
                <SoundPanel />              ← Volume, speaking speed, profile in use
                <LastSpoken />              ← The lines the game sent, every word clickable
                <WordEditor />              ← Dialog: how a word should be said
              </HomePage>
              <VoicesPage>                  ← /voices: every voice, test text, upload and restore
                <SpeakerVoices />           ← Tab "Who speaks how": voices chosen for named speakers
              </VoicesPage>
              <DictionaryPage>              ← /dictionary: the words and their spellings
                <WordEditor />
              </DictionaryPage>
              <SettingsPage />              ← /settings: application, game link, profiles, about
              <RequireDebug>
                <LogsPage />                ← /logs
              </RequireDebug>
            </Outlet>
          </TooltipProvider>
        </QueryClientProvider>
      </App>
    </RouterProvider>
  </I18nextProvider>
</StrictMode>
```

## Key Components

- **Page / Panel / StateDot** (`components/Page.tsx`): the frame every page uses: a heading with a description, titled boxes, and the coloured dot for a state. Colours, radii and fonts are defined once in `index.css`; the fonts are the system's own, so nothing is fetched from the internet.
- **Sidebar**: Navigation links, volume control, game connection indicator (connected/connecting/not connected) and speech engine indicator (ready/starting/not running, from the server's `/health`). How a state is shown is decided in `lib/status.ts`.
- **AudioPlayer**: Renders nothing. Owns the shared `AudioContext`, the `AudioScheduler` and its `StreamPlayer`s, and tells the main process when it is ready to receive lines (`playerReady`). It also records every line the game sends in the store (`lines`), and the voice the speech server chose for it once the server has answered.
- **HomePage**: Status of the game link and the speech engine, the sound settings (volume, the speaking speed of the profile in use, and the profile itself when there is more than one), and **Last spoken**: the most recent 60 lines with speaker, voice and time, each with a button to say it again. The text is shown as the game wrote it, cut up by `linePieces()` so that every word is a button; words the dictionary rewrites are marked. Clicking a word opens the `WordEditor`.
- **WordEditor**: The dialog that asks how a word should be said. It can speak the word as written and in the new spelling: when it was opened from a line, the sentence that holds the word (`sentenceWith()`), in that line's voice; otherwise the word alone in the dictionary's test voice. Saving goes through `saveDictionary`.
- **DictionaryPage**: Adds words, lists them (search, switch on and off, edit, remove, play), and previews what the dictionary makes of a sentence. Every change is saved at once. The test voice is kept in `localStorage`.
- **VoicesPage**: Lists the speech server's voices (`GET /voices`) in three tabs: races, other voices, characters. A test sentence (editable, kept in `localStorage`, with a default in the app's language) is spoken in a voice by its play button, through `audio/test-voice.ts`: one more `StreamPlayer` on the shared output, so volume and speaking rate are those of game lines. A file chosen for a voice is sent to `PUT /voices/{id}/clip`; a voice from an upload can be restored (`DELETE`). The naming and grouping rules live in `lib/voices.ts` and `lib/voice-names.ts`.
- **SpeakerVoices**: The fourth tab of the Voices page. Lists the voices the user chose for speakers they named (`Preset.voiceOverrides` of the profile in use), with a form to add one. These win over every choice the speech server would make itself.
- **SettingsPage**: Language, launch on startup, plugin port, connect/disconnect, the profiles (use, rename, create, delete; "Default" cannot be deleted), and the about box.

## Speaking on request

`lib/speak.ts` (`useSpeak`) is what every play button outside the Voices page uses: one
thing plays at a time, pressing the button of what is playing stops it, and an error from
the speech server is returned for display. The audio goes through `audio/test-voice.ts`
(`playTestLine` for a chosen voice, `replayLine` for a line with its speaker details).
