"""Voice clips the user uploads from the app's Voices page.

An upload is stored as ``voices/uploads/<voice id>.wav`` and takes that voice's
place (or adds a voice to the group) the next time the library is read. It can
be used at once from its speaker embedding; the full-quality prompt needs the
codec's encoder, which the server runs when the graphics card has room for it
(see ``server._finish_uploads``).
"""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np

from . import audio
from .voices import AUDIO_EXTS, UPLOADS, encoded_path

MAX_BYTES = 64 * 2**20
MIN_SECONDS = 3.0
MAX_SECONDS = 30.0


class ClipError(ValueError):
    """The file cannot be used as a voice. The message is meant for the user."""


def read_clip(data: bytes) -> tuple[np.ndarray, int]:
    """Decodes an uploaded file to mono speech, trimmed and levelled: ``(samples, sample rate)``."""
    import soundfile as sf

    if len(data) > MAX_BYTES:
        raise ClipError("The file is too large (64 MB at most). 5 to 20 seconds of speech is all that is used.")
    try:
        wav, sr = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
    except Exception as e:
        raise ClipError("This file could not be read as audio. Use a WAV, MP3, FLAC or OGG file.") from e
    if sr < 16000:
        raise ClipError(f"The recording's sample rate is {sr} Hz; 16000 Hz or more is needed.")
    mono = np.ascontiguousarray(wav.mean(axis=1), dtype=np.float32)
    if not len(mono) or float(np.abs(mono).max()) < 0.01:
        raise ClipError("The recording is silent.")
    mono = audio.trim(mono, sr, lead=True, tail=True)
    seconds = len(mono) / sr
    if seconds < MIN_SECONDS:
        raise ClipError(f"The recording has only {seconds:.1f} seconds of sound. "
                        "Use 5 to 20 seconds of one person speaking clearly.")
    mono = mono[: int(MAX_SECONDS * sr)]
    return (mono * (0.9 / float(np.abs(mono).max()))).astype(np.float32), sr


def clip_path(voices_dir: Path, voice_id: str) -> Path | None:
    """The uploaded clip for a voice, if there is one."""
    return next((voices_dir / UPLOADS / f"{voice_id}{ext}" for ext in AUDIO_EXTS
                 if (voices_dir / UPLOADS / f"{voice_id}{ext}").exists()), None)


def remove(voices_dir: Path, voice_id: str) -> bool:
    """Deletes a voice's uploaded clip and what was derived from it. False if there was none."""
    found = False
    while (clip := clip_path(voices_dir, voice_id)) is not None:
        encoded_path(clip).unlink(missing_ok=True)
        clip.unlink()
        found = True
    return found


def store(voices_dir: Path, voice_id: str, data: bytes) -> Path:
    """Checks an uploaded file and keeps it as the clip for ``voice_id``. Raises ClipError."""
    import soundfile as sf

    mono, sr = read_clip(data)
    remove(voices_dir, voice_id)
    folder = voices_dir / UPLOADS
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{voice_id}.wav"
    tmp = folder / f".{voice_id}.part"
    sf.write(str(tmp), mono, sr, format="WAV", subtype="PCM_16")
    tmp.replace(dest)
    return dest


def is_encoded(clip: Path) -> bool:
    """True when the clip's full-quality prompt (tools/encode_voices.py) is up to date."""
    enc = encoded_path(clip)
    try:
        return enc.stat().st_mtime >= clip.stat().st_mtime
    except OSError:
        return False
