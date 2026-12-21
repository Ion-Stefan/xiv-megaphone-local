# Local speech server

Runs ZONOS3-Mini with the ZAC-1 codec on this computer's GPU and streams speech to
the desktop app. Details: [docs/backend/local-tts.md](../../docs/backend/local-tts.md).

```bash
./run.sh                                         # http://127.0.0.1:57576
curl -s http://127.0.0.1:57576/health
curl -s "http://127.0.0.1:57576/tts/speak?format=wav&speaker=Guard&race=Hyur&gender=Male&text=Well+met." -o test.wav
.venv/bin/python -m unittest discover tests      # no GPU needed
```

## Setting up from scratch

1. Python 3.12 or newer with a CUDA build of PyTorch:
   `python -m venv .venv && .venv/bin/pip install -r requirements.txt`
2. Model files (not in the repository):
   - `models/zonos3-hf/` — ZONOS3-Mini in Transformers format
     (`model.safetensors`, `tokenizer.json`, `processor_config.json`, `voices/`), from
     [Zyphra/ZONOS3-Mini](https://huggingface.co/Zyphra/ZONOS3-Mini)
   - `models/zac-1/` — the ZAC-1 codec (`model.safetensors`, `config.json`), see
     [Zyphra/ZAC-1](https://github.com/Zyphra/ZAC-1)
3. Voices: `voices/audio/*.mp3` and their encoded form in `voices/encoded/` are part
   of this folder. New clips need `tools/encode_voices.py` (server stopped).

## Folders

| Folder | Contents |
|--------|----------|
| `megaphone_tts/` | The server: HTTP routes, line queue and cache, voice library, engines |
| `voices/` | Roster, rules, reference clips, encoded clips, your own clips in `custom/` |
| `models/` | Model weights |
| `cache/` | Compiled model code, voice prompt states, finished lines. Safe to delete; rebuilt on demand |
| `tools/` | Benchmarks, checks and voice preparation |
| `tests/` | Unit tests |
