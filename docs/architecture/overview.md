# Architecture Overview

xiv-megaphone is an Electron desktop application with three layers, plus a speech
server that runs on the same computer ([local-tts](../backend/local-tts.md)):

## Layers

| Layer | Path | Runtime | Role |
|-------|------|---------|------|
| **Main process** | `src/main/` | Node.js | Window management, WebSocket TTS client, file I/O, IPC handlers |
| **Preload** | `src/preload/` | Browser | Bridges main and renderer via `contextBridge` |
| **Renderer** | `src/mainview/` | Browser | React 19 SPA with hash-based routing |

## Tech Stack

| Concern | Technology |
|---------|-----------|
| Desktop shell | Electron 41 |
| Bundler | electron-vite + Vite 6 |
| UI framework | React 19 + React Router 7 |
| Styling | Tailwind CSS 4 + shadcn/ui (Radix primitives) |
| State (client) | Zustand 5 |
| State (server) | TanStack React Query 5 |
| Validation of build-time settings | Zod 4 |
| Icons | lucide-react |
| Linter | Biome 2 |

## Communication Channels

1. **IPC** — Main process ↔ Renderer via preload bridge (presets, connection, logs, streams)
2. **WebSocket** — Main process ↔ FFXIV TextToTalk plugin (dialogue events)
3. **HTTP** — Renderer → speech server on `127.0.0.1:57576` (create a line, stream its audio, health).
   This is the only network traffic the app produces; there are no accounts, telemetry or update checks.
