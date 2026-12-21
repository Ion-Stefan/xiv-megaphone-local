# Development Setup

Everything runs on one machine. The game and the desktop app run on Windows; the
speech server runs wherever the GPU-enabled Python environment lives (on the
reference machine: WSL2, which Windows reaches through `localhost`).

## Prerequisites

- Node.js 20.19+ with npm (Bun also works for the frontend scripts)
- For the speech server: Python 3.12+, an NVIDIA GPU with 6 GB+ of memory and a
  CUDA build of PyTorch. See [local-tts](../backend/local-tts.md).

## Environment

`frontend/.env` holds the only setting the app needs:

| Variable | Default | Meaning |
|----------|---------|---------|
| `VITE_BACKEND_URL` | `http://127.0.0.1:57576` | Where the speech server listens |
| `VITE_DEBUG` | `false` | Shows the Logs page and prints per-line timing (`[tts-timing]`) to the console |

`src/shared/env.ts` reads these from `import.meta.env` (renderer) or `process.env`
(main process). There are no secrets and no other endpoints.

## Running

```bash
# speech server
cd svc/local-tts && ./run.sh

# desktop app with hot reload (needs a desktop session)
cd frontend && npm ci && npm run dev
```

`mprocs` at the repository root starts both.

## Trying it without the game

`frontend/scripts/fake-game.mjs` listens where TextToTalk would (port 57575) and
sends lines to the app:

```bash
cd frontend
node scripts/fake-game.mjs                        # a short scene with several characters
node scripts/fake-game.mjs --volume 0             # the same, played silently
node scripts/fake-game.mjs --speaker Alisaie --race Elezen --gender Female "Do keep up."
node scripts/fake-game.mjs --party --speaker "Mina Kupopo" --race Lalafell --gender Female "Pull in ten!"   # party chat
```

The game must not be running at the same time (TextToTalk uses the same port).

## Tests

```bash
cd frontend && npm test && npm run lint
cd svc/local-tts && .venv/bin/python -m unittest discover tests
```
