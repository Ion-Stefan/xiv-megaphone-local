
# xiv-megaphone (local edition)

Electron + React desktop app that speaks unvoiced Final Fantasy XIV dialogue, with a
speech server that runs a voice-cloning model on this computer. Nothing leaves the
machine: there are no accounts, no cloud database, no telemetry and no auto-update.

## Layout

| Path | What |
|------|------|
| `frontend/` | The desktop app (Electron 41, React 19, electron-vite, Biome, vitest) |
| `svc/local-tts/` | The speech server (Python, ZONOS3-Mini + ZAC-1 codec on the GPU) |
| `docs/` | Living docs, the source of truth. Update them when the application changes. |

## Commands

### Frontend (`frontend/`)

| Command | Description |
|---------|-------------|
| `npm ci` | Install dependencies |
| `npm test` | Run unit tests (vitest) |
| `npm run lint` | Lint with Biome |
| `npm run build` | Build to `build/` |
| `scripts/package-win.sh [dest]` | Build the Windows app from Linux/WSL (optionally copy it and a launcher to `dest`) |
| `node scripts/fake-game.mjs` | Pretend to be the game's TextToTalk plugin and send test lines |
| `CHROME=<chrome> node scripts/make-icons.mjs` | Draw the logo again and write every icon file made from it |

### Speech server (`svc/local-tts/`)

| Command | Description |
|---------|-------------|
| `./run.sh` | Start the server on `http://127.0.0.1:57576` |
| `.venv/bin/python -m unittest discover tests` | Run unit tests (no GPU needed) |
| `.venv/bin/python tools/bench_http.py` | Measure time to first audio over HTTP |
| `.venv/bin/python tools/voice_worksheet.py <page.html>` | Write a copy-and-paste worksheet of the voices that still lack a recording |
| `.venv/bin/python tools/derive_voices.py` | Make the children's voices again from the recordings named in the roster (`made_from`) |
| `.venv/bin/python tools/encode_voices.py` | Encode new reference clips (stop the server first: needs ~6.5 GB VRAM) |

## Documentation

- [Status: progress, known problems, next steps](STATUS.md)
- [Docs index](docs/index.md)
- [Speech server](docs/backend/local-tts.md)
