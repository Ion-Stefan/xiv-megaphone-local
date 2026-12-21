#!/bin/bash
# Installs the desktop app's dependencies. The speech server has its own
# environment: see svc/local-tts/README.md.
set -e

cd "$(dirname "$0")/frontend"
npm ci
