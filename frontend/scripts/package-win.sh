#!/usr/bin/env bash
# Builds a ready-to-run Windows copy of the app from Linux or WSL.
# No Node.js is needed on the Windows side: the result is a plain folder with
# xiv-megaphone.exe in it.
#
#   scripts/package-win.sh            -> out/xiv-megaphone-win32-x64/
#   scripts/package-win.sh /mnt/c/... -> also copies the result there
#
# (electron-forge's packager stops silently under recent Node versions while
# unpacking Electron, so this does the same few steps directly.)
set -euo pipefail
cd "$(dirname "$0")/.."

VERSION=$(node -p "require('./node_modules/electron/package.json').version")
NAME=electron-v$VERSION-win32-x64.zip
OUT=out/xiv-megaphone-win32-x64
CACHE=${XDG_CACHE_HOME:-$HOME/.cache}/electron

echo "== building the app"
npx electron-vite build >/dev/null

echo "== Electron $VERSION for Windows"
ZIP=$(find "$CACHE" -name "$NAME" 2>/dev/null | head -1)
if [ -z "$ZIP" ]; then
  mkdir -p "$CACHE/manual"
  ZIP=$CACHE/manual/$NAME
  curl -fL --progress-bar -o "$ZIP" "https://github.com/electron/electron/releases/download/v$VERSION/$NAME"
fi
# Never unpack a runtime that does not match the published checksum.
SUMS=$(curl -fsSL "https://github.com/electron/electron/releases/download/v$VERSION/SHASUMS256.txt")
WANT=$(printf '%s\n' "$SUMS" | awk -v n="*$NAME" '$2 == n {print $1}')
HAVE=$(sha256sum "$ZIP" | cut -d' ' -f1)
if [ -z "$WANT" ] || [ "$WANT" != "$HAVE" ]; then
  echo "checksum of $ZIP does not match the Electron release ($HAVE, expected ${WANT:-unknown})" >&2
  exit 1
fi

echo "== assembling $OUT"
rm -rf "$OUT"
mkdir -p "$OUT"
unzip -q "$ZIP" -d "$OUT"
mv "$OUT/electron.exe" "$OUT/xiv-megaphone.exe"
rm -f "$OUT/resources/default_app.asar"

APP=$OUT/resources/app
mkdir -p "$APP"
cp package.json "$APP/"
cp -r build "$APP/build"
cp resources/connected.ico resources/disconnected.ico "$OUT/resources/"

# Only what the app needs at run time, installed fresh from the lockfile.
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
cp package.json package-lock.json "$STAGE/"
(cd "$STAGE" && npm ci --omit=dev --ignore-scripts --no-audit --no-fund >/dev/null)
mv "$STAGE/node_modules" "$APP/node_modules"

echo "   $(du -sh "$OUT" | cut -f1) in $OUT"

if [ $# -ge 1 ]; then
  DEST=$1
  echo "== copying to $DEST"
  mkdir -p "$DEST"
  rm -rf "$DEST/app"
  cp -r "$OUT" "$DEST/app"
  # A launcher that starts the speech server inside WSL when it is not running yet.
  SERVER_DIR=$(cd ../svc/local-tts && pwd)
  DISTRO=${WSL_DISTRO_NAME:-}
  if [ -n "$DISTRO" ]; then
    sed -e "s|@DISTRO@|$DISTRO|g" -e "s|@SERVER_DIR@|$SERVER_DIR|g" scripts/start-megaphone.cmd.in \
      | sed 's/$/\r/' > "$DEST/Start XIV Megaphone.cmd"
    echo "   launcher: $DEST/Start XIV Megaphone.cmd"
  fi
fi
echo "done"
