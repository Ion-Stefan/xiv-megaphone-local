# Building and Packaging

## Build

```bash
cd frontend
npm run build
```

Uses electron-vite to build three targets into `build/`: `main`, `preload`, `renderer`.

## Windows app

```bash
cd frontend
scripts/package-win.sh                                   # -> out/xiv-megaphone-win32-x64/
scripts/package-win.sh /mnt/c/Users/<you>/xiv-megaphone-local
```

The script runs on Linux or WSL, so no Node.js is needed on Windows. It

1. builds the app,
2. takes the Electron runtime for Windows from the local Electron cache (or downloads
   it) and checks it against the checksums of the Electron release,
3. puts `build/`, `package.json` and the production dependencies into `resources/app`,
4. with a destination, copies the result to `<dest>/app` and writes
   `<dest>/Start XIV Megaphone.cmd`. Under WSL that launcher starts the speech server
   inside the distribution (`wsl.exe -d <distro> --cd svc/local-tts -- ./run.sh`,
   skipped when the server already answers) and then the app.

The result is a plain folder; there is no installer, no code signing and no
auto-update. Rebuild and copy again to update it.

`electron-forge` is still configured (`forge.config.js`), but its packager stops
silently while unpacking Electron under recent Node.js versions, which is why the
script exists. Publishing and `update-electron-app` were removed.

## The logo and the icons

The logo is drawn by `frontend/scripts/make-icons.mjs` (the `logo()` function at its
top is the drawing). Running it writes everything that shows the logo:

| File | Used for |
|------|----------|
| `art-assets/logo.svg` | The sidebar |
| `art-assets/logo-256.png` | The window's icon, the README |
| `resources/app.ico` | The program's icon (16 to 256 pixels) |
| `resources/connected.ico` | The tray icon while the game is connected |
| `resources/disconnected.ico` | The tray icon while it is not: grey, without the sound waves |

```
CHROME=/path/to/chrome node scripts/make-icons.mjs
```

It needs a Chrome or Chromium to turn the drawing into pixels, and nothing else: the
PNG and ICO files are written by the script itself. Sizes up to 24 pixels use a bolder
cut of the drawing so that the tray icon stays readable.
