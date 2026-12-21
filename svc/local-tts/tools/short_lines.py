"""How often does the model keep talking after a very short line?

Synthesises short lines with several seeds, transcribes them (Whisper, on the
CPU) and counts runs that did not end or that contain extra words.

    .venv/bin/python tools/short_lines.py --modes embedding,codes --rates none,14.5
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TEXTS = ["Hm.", "Yes.", "What?", "Kupo!", "Well met.", "Thank you.", "Over here!", "Ah, there you are.",
         "Thank you, my friend.", "Well met, adventurer! The Scions have need of your aid."]
# Endings the dialogue chunker can produce, and lines with no punctuation at all.
EDGE_TEXTS = ["Thank you", "Hm", "Over here", "Wait,", "However,", "And so,", "I see...", "No!", "Indeed.",
              "Farewell, friend", "Is that so?", "Good morning"]


def words(s: str) -> list[str]:
    return re.sub(r"[^a-z0-9' ]+", " ", s.lower()).split()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--voices", default="Rupert,Savannah")
    ap.add_argument("--modes", default="embedding,codes")
    ap.add_argument("--rates", default="none")
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--show", type=int, default=5)
    ap.add_argument("--library", action="store_true")
    ap.add_argument("--edge", action="store_true", help="also test unpunctuated and comma-ended lines")
    ap.add_argument("--out", default="", help="write the bad clips here as WAV")
    args = ap.parse_args()
    warnings.filterwarnings("ignore")
    logging.basicConfig(level=logging.ERROR)
    import torchaudio.functional as AF
    from transformers import pipeline

    from megaphone_tts.config import settings
    from megaphone_tts.engines import load_engine
    from megaphone_tts.voices import Voice, VoiceLibrary

    eng = load_engine(settings)
    if args.library:
        lib = VoiceLibrary.load(settings.voices_dir, standins=eng.builtin_voices())
        chosen = [lib.voices[v] for v in args.voices.split(",")]
    else:
        builtin = eng.builtin_voices()
        chosen = [Voice(n, builtin[n]["path"], "", "builtin", "pool") for n in args.voices.split(",")]
    asr = pipeline("automatic-speech-recognition", model="openai/whisper-base.en", device=-1)
    for mode in args.modes.split(","):
        for rate in args.rates.split(","):
            eng.voice_mode = mode
            eng.rate = None if rate == "none" else float(rate)
            eng.forget_prefixes()
            n = runaway = extra_total = missing = redone = 0
            per_byte, bad, first = [], [], []
            texts = TEXTS + (EDGE_TEXTS if args.edge else [])
            for v in chosen:
                state = eng.prepare(v)
                for text in texts:
                    for seed in range(args.seeds):
                        stats: dict = {}
                        blocks = list(eng.synthesize(text, state, stats=stats, seed=seed))
                        audio = np.concatenate(blocks) if blocks else np.zeros(1, np.float32)
                        hyp = ""
                        if len(audio) > 4000:
                            wav = AF.resample(torch.from_numpy(audio), eng.sample_rate, 16000).numpy()
                            hyp = asr({"raw": wav, "sampling_rate": 16000})["text"].strip()
                        extra = max(0, len(words(hyp)) - len(words(text)))
                        lost = max(0, len(words(text)) - len(words(hyp)))
                        is_bad = extra >= 2 or not stats.get("ended", True)
                        n += 1
                        runaway += is_bad
                        extra_total += extra
                        missing += lost >= 2
                        redone += stats.get("attempts", 1) > 1
                        first.append(stats.get("first_audio_s", 0.0) * 1000)
                        per_byte.append(stats.get("audio_s", 0.0) / max(1, len(text.encode())))
                        if is_bad and args.out:
                            import soundfile as sf
                            Path(args.out).mkdir(parents=True, exist_ok=True)
                            sf.write(str(Path(args.out) / f"{v.id}_{n}.wav"), audio, eng.sample_rate)
                        if is_bad:
                            bad.append(f"{v.id}: {text!r} -> {stats.get('audio_s', 0):.1f}s {hyp[:70]!r}")
                        time.sleep(0.05)   # be a polite GPU tenant
            print(f"mode={mode:9s} rate={rate:5s}: runaway {runaway}/{n} ({100 * runaway / n:.0f}%), "
                  f"extra words {extra_total}, dropped-words clips {missing}, "
                  f"redone {redone}, first audio median {np.median(first):.0f} ms / worst {max(first):.0f} ms, "
                  f"median {1 / np.median(per_byte):.1f} bytes/s", flush=True)
            for b in bad[: args.show]:
                print("     ", b, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
