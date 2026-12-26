# xiv-megaphone

Text-to-speech for Final Fantasy XIV that runs entirely on your own computer: an
Electron + React desktop app and a local speech server with a voice-cloning model.

Current state, known problems and next steps: [STATUS.md](../STATUS.md).

## Topics

### Architecture

- [overview](architecture/overview.md) — the three Electron layers, the speech server, tech stack
- [ipc](architecture/ipc.md) — IPC channels: main ↔ preload ↔ renderer
- [tts-streaming](architecture/tts-streaming.md) — how a line travels from the game to the speakers
- [tts-client](architecture/tts-client.md) — WebSocket client library

### Speech server

- [local-tts](backend/local-tts.md) — model, voices, HTTP API, settings, measured speed

### Frontend

- [component-tree](frontend/component-tree.md) — React component hierarchy, routing, pages
- [state-management](frontend/state-management.md) — Zustand, React Query, local form state
- [i18n](frontend/i18n.md) — UI locale resolution, persistence, IPC, and supported languages

### Development

- [setup](development/setup.md) — prerequisites, running locally, trying it without the game
- [building](development/building.md) — building and packaging for Windows
