"""Turns reference clips into what the model is prompted with.

For every clip under voices/audio, voices/custom and voices/uploads this writes
voices/encoded/<dir>__<name>.safetensors holding

  * `embedding`: the 192-number speaker embedding, and
  * `codes`: the clip as codec frames. Prompting with these keeps the model
    on script for very short lines far better than the embedding alone.

The codec *encoder* is large (4.5 GB), so this is an offline step: run it with
the server stopped. Clips whose encoded file is up to date are skipped.

    .venv/bin/python tools/encode_voices.py [--force] [--half] [--device cuda|cpu] [--max-seconds 20]
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from megaphone_tts import audio as A  # noqa: E402
from megaphone_tts.config import settings  # noqa: E402
from megaphone_tts.voices import AUDIO_EXTS, UPLOADS, encoded_path  # noqa: E402


def load_clip(path: Path, sr: int, max_seconds: float) -> np.ndarray:
    import soundfile as sf
    import torchaudio.functional as AF

    wav, file_sr = sf.read(str(path), dtype="float32", always_2d=True)
    mono = torch.from_numpy(wav.mean(axis=1))
    if file_sr != sr:
        mono = AF.resample(mono, file_sr, sr)
    clip = A.trim(mono.numpy(), sr, lead=True, tail=True)
    clip = A.cut_at_pause(clip, sr, max_seconds)     # a clip that stops mid-word is a poor prompt
    peak = float(np.abs(clip).max()) if len(clip) else 0.0
    return clip * (0.9 / peak) if peak > 0 else clip


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--voices", default=str(settings.voices_dir))
    ap.add_argument("--models", default=str(settings.models_dir))
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    ap.add_argument("--max-seconds", type=float, default=16.0,
                    help="longer recordings are cut at a pause before this point")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--half", action="store_true",
                    help="half precision: 2.7 GB instead of 5.3 GB of GPU memory, slightly different frames")
    ap.add_argument("--pause", type=float, default=0.05, help="seconds to idle between clips")
    ap.add_argument("--only", default="", help="comma-separated clip name prefixes")
    args = ap.parse_args()
    warnings.filterwarnings("ignore")
    logging.basicConfig(level=logging.WARNING)

    voices = Path(args.voices)
    clips = [p for d in ("audio", "custom", UPLOADS) if (voices / d).is_dir()
             for p in sorted((voices / d).iterdir()) if p.suffix.lower() in AUDIO_EXTS]
    if args.only:
        prefixes = tuple(args.only.split(","))
        clips = [p for p in clips if p.stem.startswith(prefixes)]
    todo = [p for p in clips if args.force or not encoded_path(p).exists()
            or encoded_path(p).stat().st_mtime < p.stat().st_mtime]
    print(f"{len(clips)} clips, {len(todo)} to encode")
    if not todo:
        return 0
    if args.device == "cuda":
        free, total = torch.cuda.mem_get_info()
        need = 3.9 if args.half else 6.8
        if free < need * 2**30:
            print(f"only {free / 2**30:.1f} GB of GPU memory is free; the encoder needs ~{need} GB. "
                  "Stop the TTS server and the game" + ("" if args.half else ", pass --half,") + " or pass --device cpu.")
            return 2

    from safetensors import safe_open
    from safetensors.torch import save_file
    from transformers import AutoModel
    from transformers.models.zac.feature_extraction_zac import ZacFeatureExtractor
    from transformers.models.zac.modeling_zac import ZacModel
    from transformers.models.zonos3_mini.configuration_zonos3_mini import Zonos3MiniConfig
    from transformers.models.zonos3_mini.feature_extraction_zonos3_mini import Zonos3MiniFeatureExtractor
    from transformers.utils import logging as hf_logging

    hf_logging.set_verbosity_error()
    hf_logging.disable_progress_bar()
    logging.getLogger("kernels").setLevel(logging.ERROR)
    lm_dir, codec_dir = Path(args.models) / "zonos3-hf", Path(args.models) / "zac-1"
    codec_fe = ZacFeatureExtractor.from_pretrained(str(codec_dir))
    sr = codec_fe.sampling_rate
    dev = args.device

    # Pass 1: speaker embeddings (small model). Done first and unloaded, so it never
    # shares the GPU with the codec encoder, which nearly fills an 8 GB card.
    t0 = time.perf_counter()
    cfg = Zonos3MiniConfig.from_pretrained(str(lm_dir))
    spk = AutoModel.from_config(cfg.speaker_encoder_config, dtype=torch.float32)
    state = {}
    with safe_open(str(lm_dir / "model.safetensors"), framework="pt") as st:
        for key in st.keys():
            for prefix in ("speaker_encoder.", "model.speaker_encoder."):
                if key.startswith(prefix):
                    state[key[len(prefix):]] = st.get_tensor(key).float()
    spk.load_state_dict(state, strict=True)
    spk = spk.eval().to(dev)
    proc = json.loads((lm_dir / "processor_config.json").read_text())
    spk_fe = Zonos3MiniFeatureExtractor(**{k: v for k, v in proc["feature_extractor"].items()
                                           if k != "feature_extractor_type"})
    embeddings: dict[Path, torch.Tensor] = {}
    for path in todo:
        clip = load_clip(path, sr, args.max_seconds)
        if len(clip) < 0.5 * sr:
            print(f"  {path.name}: too short after trimming, skipped")
            continue
        with torch.no_grad():
            feats = spk_fe(clip, sampling_rate=sr, return_tensors="pt")
            out = spk(feats["input_features"].to(dev), input_features_mask=feats["input_features_mask"].to(dev))
        embeddings[path] = out.speaker_embeddings[0].float().cpu()
    del spk
    if dev == "cuda":
        torch.cuda.empty_cache()
    print(f"{len(embeddings)} speaker embeddings in {time.perf_counter() - t0:.1f} s")

    # Pass 2: codec frames. Encoder + quantizer only; the decoder half is not needed.
    t0 = time.perf_counter()
    dtype = torch.float16 if args.half else torch.float32
    codec = ZacModel.from_pretrained(str(codec_dir), decoder_config=None, dtype=dtype,
                                     device_map=dev if dev == "cuda" else None).eval()
    if dev != "cuda":
        codec = codec.to(dev)
    print(f"codec encoder loaded in {time.perf_counter() - t0:.1f} s on {dev}")
    out_dir = voices / "encoded"
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    for path, emb in embeddings.items():
        clip = load_clip(path, sr, args.max_seconds)
        with torch.no_grad():
            inputs = codec_fe(clip, sampling_rate=sr, return_tensors="pt")
            inputs = {k: (v.to(dev, dtype) if v.is_floating_point() else v.to(dev)) for k, v in inputs.items()}
            enc = codec.encode(**inputs)
            codes = enc.audio_codes[0][:, enc.audio_codes_mask[0].bool()].T.contiguous()
        save_file({"embedding": emb, "codes": codes.to(torch.int32).cpu()}, str(encoded_path(path)),
                  metadata={"source": path.name, "seconds": f"{len(clip) / sr:.2f}"})
        time.sleep(args.pause)
    print(f"{len(embeddings)} clips encoded in {time.perf_counter() - t0:.1f} s -> {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
