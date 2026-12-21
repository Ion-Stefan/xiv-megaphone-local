# Component Tree

## Routing

Hash-based routing with React Router 7. There is no sign-in; every route is available at once.

| Route | Page |
|-------|------|
| `/` | App (layout) |
| `/` (index) | PresetList |
| `/preset/:id` | PresetEditPage |
| `/voices` | VoicesPage |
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
            <Sidebar />                     ← Nav + game connection + speech engine status + volume
            <Outlet>
              <PresetList />                ← / (index)
              <PresetEditPage>              ← /preset/:id
                <PresetForm>
                  <Tabs>
                    <GeneralTab />          ← Name, speaking rate
                    <VoiceOverridesTab />   ← Character → voice mappings
                      <OverrideRow />       ← Individual override row
                    <LexiconTab />          ← Term → pronunciation replacements
                  </Tabs>
                </PresetForm>
              </PresetEditPage>
              <VoicesPage />                ← /voices: every voice, test text, upload and restore
              <SettingsPage />              ← /settings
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

- **Sidebar**: Navigation links, game connection indicator (connected/connecting/disconnected), speech engine indicator (ready/starting/not running, from the server's `/health`), volume control
- **PresetList**: Grid of saved presets, active preset selector, create/delete actions
- **PresetForm**: Tabbed form for editing a preset's general settings, voice overrides, and lexicon
- **AudioPlayer**: Renders nothing. Owns the shared `AudioContext`, the `AudioScheduler` and its `StreamPlayer`s, and tells the main process when it is ready to receive lines (`playerReady`)
- **VoicesPage**: Lists the speech server's voices (`GET /voices`) in three tabs: races, other voices, characters. A test sentence (editable, kept in `localStorage`, with a default in the app's language) is spoken in a voice by its play button, through `audio/test-voice.ts`: one more `StreamPlayer` on the shared output, so volume and speaking rate are those of game lines. A file chosen for a voice is sent to `PUT /voices/{id}/clip`; a voice from an upload can be restored (`DELETE`). The naming and grouping rules live in `lib/voices.ts`
- **SettingsPage**: Language, launch on startup, plugin port, connect/disconnect
