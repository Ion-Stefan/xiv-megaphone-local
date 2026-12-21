"""Checks the lean streaming language model against the Transformers reference.

Both models are given the same prompt and the same audio frames (teacher
forcing) and their logits are compared position by position. Run from
svc/local-tts:

    .venv/bin/python tools/check_lm.py [--device cuda|cpu]
"""

from __future__ import annotations

import argparse
import logging
import sys
import warnings
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from megaphone_tts.engines.zonos3_lm import LeanLM  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=str(ROOT / "models" / "zonos3-hf"))
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    ap.add_argument("--frames", type=int, default=40)
    args = ap.parse_args()
    warnings.filterwarnings("ignore")
    logging.disable(logging.WARNING)
    from safetensors.torch import load_file
    from transformers import AutoTokenizer, Zonos3MiniForConditionalGeneration

    dev = args.device
    tok = AutoTokenizer.from_pretrained(args.model)
    voice = load_file(f"{args.model}/voices/Rupert.safetensors")
    text = "Well met, adventurer! The Scions have need of your aid."
    prompt = "<|speaker|><|loudness_unknown|><|fmax_unknown|><|speaking_rate_unknown|><|zonos_bos|>" + text + "<|zonos_eos|>"
    ids = tok(prompt, add_special_tokens=False).input_ids

    lean = LeanLM(Path(args.model), dev, expert_dtype=torch.float32)
    prefill = lean.silence_prefill(3)
    # real codes of the voice, delayed, as the frames to force
    codes = voice["codes"].long()[: args.frames]
    n, k = codes.shape
    frame_idx = torch.arange(n + k - 1)[:, None] - torch.arange(k)[None]
    delayed = codes.gather(0, frame_idx.clamp(0, n - 1)).masked_fill((frame_idx < 0) | (frame_idx >= n), lean.bos_id)
    delayed = delayed[k - 1 : n]  # only fully valid delayed frames
    frames = torch.cat([prefill, delayed])

    ref = Zonos3MiniForConditionalGeneration.from_pretrained(args.model, dtype=torch.float32).to(dev).eval()
    input_ids = torch.tensor([ids + [lean.audio_token_id] * len(frames)], device=dev)
    with torch.inference_mode():
        out = ref(
            input_ids=input_ids,
            audio_input_ids=frames[None].to(dev),
            speaker_embeddings=voice["embedding"][None].to(dev),
            use_cache=False,
        )
    ref_logits = out.logits[0, len(ids) :].float().cpu()  # one row per audio position
    del ref, out
    if dev == "cuda":
        torch.cuda.empty_cache()

    def run(tag: str) -> float:
        lean.reset()
        embeds = lean.embed_text(ids)
        embeds[0] = lean.embed_speaker(voice["embedding"])[0]
        lean.feed(embeds)
        got = torch.stack([lean.step_logits(f).cpu() for f in frames])
        diff = (got - ref_logits).abs()
        agree = (got.argmax(-1) == ref_logits.argmax(-1)).float().mean().item()
        p, q = got.softmax(-1), ref_logits.softmax(-1)
        tv = 0.5 * (p - q).abs().sum(-1).max().item()
        print(
            f"{tag}: positions={len(frames)} max|dlogit|={diff.max().item():.4f} mean|dlogit|={diff.mean().item():.5f} "
            f"argmax agreement={agree * 100:.1f}% worst total-variation={tv:.4f}"
        )
        return diff.max().item()

    worst = run("eager, float32 experts")
    ok = worst < 0.05
    if dev == "cuda":
        lean.compile()
        worst_g = run("after CUDA-graph capture (prompt replayed, steps eager)")
        ok = ok and worst_g < 0.05
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
