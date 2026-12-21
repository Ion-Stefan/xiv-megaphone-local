"""Objective checks on synthesised audio, for when nobody is listening.

  * intelligibility: transcribe with Whisper and report the word error rate
    against the text that was asked for;
  * voice identity: embed the result with the model's own speaker encoder and
    compare it with the reference voice and with the other voices.

    .venv/bin/python tools/verify_audio.py [--voices Rupert,Savannah,...] [--asr openai/whisper-base.en]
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

TEXTS = [
    "Well met, adventurer! The Scions have need of your aid.",
    "Pray speak with Minfilia in the solar, and do not tarry, for time grows short.",
    "I have three hundred gil and a map of the Black Shroud. Shall we be off?",
    "The Garleans crossed the river at dawn. We must warn the Flame General at once!",
]


def words(s: str) -> list[str]:
    return re.sub(r"[^a-z0-9' ]+", " ", s.lower().replace("\u2019", "'")).split()


def wer(ref: str, hyp: str) -> float:
    r, h = words(ref), words(hyp)
    d = np.zeros((len(r) + 1, len(h) + 1), dtype=np.int32)
    d[:, 0] = np.arange(len(r) + 1)
    d[0, :] = np.arange(len(h) + 1)
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            d[i, j] = min(d[i - 1, j] + 1, d[i, j - 1] + 1, d[i - 1, j - 1] + (r[i - 1] != h[j - 1]))
    return d[len(r), len(h)] / max(1, len(r))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--voices", default="Rupert,Savannah,Thaddeus,Sakura")
    ap.add_argument("--asr", default="openai/whisper-base.en")
    ap.add_argument("--out", default="")
    ap.add_argument("--library", action="store_true", help="use voices from the voice library instead of built-ins")
    args = ap.parse_args()
    warnings.filterwarnings("ignore")
    logging.basicConfig(level=logging.WARNING)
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
    states = {v.id: eng.prepare(v) for v in chosen}
    eng.warmup(next(iter(states.values())))
    asr = pipeline("automatic-speech-recognition", model=args.asr, device=-1)   # CPU: leave the GPU to the synthesiser
    out_dir = Path(args.out) if args.out else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)

    refs = torch.stack([states[v.id].embedding for v in chosen])
    refs = refs / refs.norm(dim=-1, keepdim=True)
    all_wer, right, total, ttfa = [], 0, 0, []
    for vi, v in enumerate(chosen):
        for ti, text in enumerate(TEXTS):
            stats: dict = {}
            t0 = time.perf_counter()
            audio = np.concatenate(list(eng.synthesize(text, states[v.id], stats=stats, seed=1000 + ti)))
            took = time.perf_counter() - t0
            wav16 = AF.resample(torch.from_numpy(audio), eng.sample_rate, 16000).numpy()
            hyp = asr({"raw": wav16, "sampling_rate": 16000})["text"].strip()
            e = wer(text, hyp)
            # speaker similarity needs a file-like path through the same encoder as reference clips
            import soundfile as sf
            import tempfile

            with tempfile.NamedTemporaryFile(suffix=".wav") as tmp:
                sf.write(tmp.name, audio, eng.sample_rate)
                emb = eng.embed_clip(Path(tmp.name))
            if out_dir:
                sf.write(out_dir / f"{v.id.replace(':', '_')}_{ti}.wav", audio, eng.sample_rate)
            sims = (refs @ (emb / emb.norm())).tolist()
            best = int(np.argmax(sims))
            right += best == vi
            total += 1
            all_wer.append(e)
            ttfa.append(stats["first_audio_s"] * 1000)
            time.sleep(0.05)
            print(f"{v.id:>12} | WER {e * 100:5.1f}% | sim own {sims[vi]:.2f} best-other "
                  f"{max(s for i, s in enumerate(sims) if i != vi) if len(sims) > 1 else float('nan'):.2f} "
                  f"| first audio {stats['first_audio_s'] * 1000:4.0f} ms | {len(audio) / eng.sample_rate / took:4.1f}x | {hyp!r}")
    print(f"\nmean WER {np.mean(all_wer) * 100:.1f}% (median {np.median(all_wer) * 100:.1f}%) over {total} clips; "
          f"closest reference was the intended voice for {right}/{total}; "
          f"first audio median {np.median(ttfa):.0f} ms, worst {max(ttfa):.0f} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
