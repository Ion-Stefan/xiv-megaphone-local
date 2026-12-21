"""Runtime settings, all overridable through MEGAPHONE_* environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _env(name: str, default: str) -> str:
    return os.environ.get(f"MEGAPHONE_{name}", default)


def _opt_float(name: str) -> float | None:
    raw = _env(name, "").strip()
    return float(raw) if raw else None


def _opt_int(name: str) -> int | None:
    raw = _env(name, "").strip()
    return int(raw) if raw else None


@dataclass(frozen=True)
class Settings:
    host: str = _env("HOST", "127.0.0.1")
    port: int = int(_env("PORT", "57576"))
    engine: str = _env("ENGINE", "auto")
    device: str = _env("DEVICE", "auto")                 # auto | cuda | cpu
    voices_dir: Path = Path(_env("VOICES_DIR", str(ROOT / "voices")))
    models_dir: Path = Path(_env("MODELS_DIR", str(ROOT / "models")))
    cache_dir: Path = Path(_env("CACHE_DIR", str(ROOT / "cache")))
    # Chunking: the first unit bounds time-to-first-audio.
    first_chunk_chars: int = int(_env("FIRST_CHUNK_CHARS", "90"))
    # A line up to this long is spoken in one take (about 20 s of speech).
    max_chunk_chars: int = int(_env("MAX_CHUNK_CHARS", "300"))
    # Finished lines kept in RAM for instant replays (MB of 16-bit PCM).
    cache_mb: int = int(_env("CACHE_MB", "128"))
    disk_cache: bool = _env("DISK_CACHE", "1") not in ("0", "false", "no")
    mp3_bitrate: int = int(_env("MP3_BITRATE", "128"))
    # A stream nobody fetched is dropped after this many seconds.
    stream_ttl: float = float(_env("STREAM_TTL", "30"))
    #: Loudness every line is brought to, in LUFS (ITU-R BS.1770).
    target_lufs: float = float(_env("TARGET_LUFS", "-21"))
    preload_voices: bool = _env("PRELOAD_VOICES", "1") not in ("0", "false", "no")
    # --- ZONOS3 engine -------------------------------------------------------
    # Frames (15 per second) generated before the first slice is decoded. The model starts
    # every unit with 4-6 frames of silence, so decoding earlier only wastes time.
    zonos_first_frames: int = int(_env("ZONOS_FIRST_FRAMES", "6"))
    # Later slices double in size up to this many frames.
    zonos_max_slice_frames: int = int(_env("ZONOS_MAX_SLICE_FRAMES", "32"))
    # Frames of already-played audio the decoder re-reads as context for a slice.
    zonos_context_frames: int = int(_env("ZONOS_CONTEXT_FRAMES", "150"))
    zonos_max_positions: int = int(_env("ZONOS_MAX_POSITIONS", "1024"))
    zonos_max_frames: int = int(_env("ZONOS_MAX_FRAMES", "900"))
    # Optional conditioning: target loudness (LUFS) and audio bandwidth (Hz). Unset = model decides.
    zonos_loudness: float | None = _opt_float("ZONOS_LOUDNESS")
    zonos_fmax: float | None = _opt_float("ZONOS_FMAX")
    # on: compile the model with torch.compile before serving (~15 s from the disk cache,
    #     about a minute the first time on a machine). off: plain CUDA graphs, ~2x slower per
    #     frame but ready at once. background: serve at once and switch when compiled
    #     (synthesis is very slow while it compiles).
    zonos_compile: str = _env("ZONOS_COMPILE", "on")
    # How many of a unit's first slices are decoded through pre-captured CUDA graphs.
    zonos_decoder_graphs: int = int(_env("ZONOS_DECODER_GRAPHS", "5"))
    # How a voice is given to the model: "codes" (reference audio frames, when the clip has
    # been encoded; most faithful) or "embedding" (speaker embedding only).
    zonos_voice_mode: str = _env("ZONOS_VOICE_MODE", "codes")
    # Speaking rate asked of the model, in UTF-8 bytes of text per second. Unset = model decides.
    zonos_rate: float | None = _opt_float("ZONOS_RATE")
    # Units of at most this many bytes play only once the model has marked their end,
    # and are redone (up to ZONOS_GUARD_TRIES times in all) if the model does not end them in time.
    zonos_guard_bytes: int = int(_env("ZONOS_GUARD_BYTES", "12"))
    zonos_guard_tries: int = int(_env("ZONOS_GUARD_TRIES", "3"))
    # Fixed sampling seed (same text + voice -> same audio). Unset = random.
    zonos_seed: int | None = _opt_int("ZONOS_SEED")


settings = Settings()

# Everything runs from local files: never phone the model hub at run time.
# (tools/fetch_models.py turns this off for itself.)
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

# torch.compile's on-disk cache: keep it with the service rather than in /tmp, so a
# reboot does not cost a one-minute recompile. Must be set before torch is imported.
os.environ.setdefault("TORCHINDUCTOR_CACHE_DIR", str(settings.cache_dir / "inductor"))
