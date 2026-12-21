#!/usr/bin/env bash
# Starts the local speech server on http://127.0.0.1:57576. Ctrl+C stops it.
# Ready in about 20 s; the very first start takes longer while the model is compiled.
cd "$(dirname "$0")"
exec .venv/bin/python -m megaphone_tts "$@"
