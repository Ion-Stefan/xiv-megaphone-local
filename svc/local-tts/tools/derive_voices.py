"""Makes the voices that the roster derives from other recordings.

A roster entry with

    "made_from": [{"voice": "lalafell_m_3", "raise": 1.17}, ...]

gets voices/audio/<id>_1.flac, <id>_2.flac, ...: the named recording with its pitch
and resonances raised by that ratio, which is how a smaller and younger speaker
sounds; pace and length stay. The children's voices are made this way, because
ElevenLabs voice design does not make children's voices. A higher ratio gives a
younger child, a lower one an older child; below 1 the voice gets bigger and older.

    .venv/bin/python tools/derive_voices.py [--only child_m] [--list]

A clip is rewritten only when it would change. New clips are then encoded like any
other: stop the server, run tools/encode_voices.py --half, start the server.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from megaphone_tts import audio as A  # noqa: E402
from megaphone_tts.config import settings  # noqa: E402
from megaphone_tts.voices import AUDIO_EXTS  # noqa: E402

LOWEST, HIGHEST = 0.7, 1.4      # beyond this a voice stops sounding like a person


def find_clip(audio_dir: Path, voice: str) -> Path | None:
    return next((audio_dir / f"{voice}{ext}" for ext in AUDIO_EXTS if (audio_dir / f"{voice}{ext}").exists()), None)


def plan(roster: dict, only: tuple[str, ...] = ()) -> list[tuple[str, str, float]]:
    """(new voice id, source voice id, ratio) for every derived voice in the roster."""
    out = []
    for entry in roster.get("voices", []):
        if only and not entry["id"].startswith(only):
            continue
        for n, part in enumerate(entry.get("made_from") or [], start=1):
            out.append((f"{entry['id']}_{n}", str(part["voice"]), float(part.get("raise", 1.0))))
    return out


def transcript_of(roster: dict, audio_dir: Path, voice: str) -> str:
    txt = audio_dir / f"{voice}.txt"
    if txt.exists():
        return txt.read_text("utf-8").strip()
    group = voice.rsplit("_", 1)[0]
    return next((e.get("text", "") for e in roster.get("voices", []) if e["id"] == group), "")


def main() -> int:
    import soundfile as sf

    ap = argparse.ArgumentParser()
    ap.add_argument("--voices", default=str(settings.voices_dir))
    ap.add_argument("--only", default="", help="comma-separated roster id prefixes")
    ap.add_argument("--list", action="store_true", help="show what would be made and stop")
    args = ap.parse_args()
    voices = Path(args.voices)
    audio_dir = voices / "audio"
    roster = json.loads((voices / "roster.json").read_text("utf-8"))
    todo = plan(roster, tuple(p for p in args.only.split(",") if p))
    if not todo:
        print("no roster entry has 'made_from'")
        return 0
    failed = 0
    for new, source, ratio in todo:
        clip = find_clip(audio_dir, source)
        if clip is None:
            print(f"  {new}: there is no recording of {source}")
            failed += 1
            continue
        if not LOWEST <= ratio <= HIGHEST:
            print(f"  {new}: 'raise' must be between {LOWEST} and {HIGHEST}, not {ratio}")
            failed += 1
            continue
        dest = audio_dir / f"{new}.flac"
        own = next((audio_dir / f"{new}{ext}" for ext in AUDIO_EXTS
                    if ext != ".flac" and (audio_dir / f"{new}{ext}").exists()), None)
        if own is not None:                     # somebody's own recording: it is not ours to replace
            print(f"  {new}: left alone, {own.name} is there (remove it to have this voice made)")
            continue
        if args.list:
            print(f"  {new}: {clip.name} raised {ratio:g} times")
            continue
        wav, sr = sf.read(str(clip), dtype="float32", always_2d=True)
        made = A.raise_voice(wav.mean(axis=1), sr, ratio)
        peak = float(np.abs(made).max()) if len(made) else 0.0
        if peak > 0.98:
            made *= 0.98 / peak
        pcm16 = A.to_int16(made)
        state = "unchanged"
        same = False
        if dest.exists():
            old, old_sr = sf.read(str(dest), dtype="int16", always_2d=True)
            same = old_sr == sr and old.shape[0] == len(pcm16) and np.array_equal(old[:, 0], pcm16)
        if not same:
            state = "written"
            sf.write(str(dest), pcm16, sr, format="FLAC", subtype="PCM_16")
        said = transcript_of(roster, audio_dir, source)
        if said:
            (audio_dir / f"{new}.txt").write_text(said + "\n", "utf-8")
        print(f"  {new}: {clip.name} raised {ratio:g} times, {len(made) / sr:.1f} s ({state})")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
