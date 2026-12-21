"""A stand-in engine that hums instead of speaking.

Used by the test-suite and to exercise the HTTP/streaming path without a model.
The pitch depends on the voice, so voice routing is audible.
"""

from __future__ import annotations

import threading
import time
import zlib
from collections.abc import Iterator
from typing import Any

import numpy as np

from ..voices import Voice
from .base import Engine


class ToneEngine(Engine):
    name = "tone"
    sample_rate = 24000

    def __init__(self, delay: float = 0.0, levels: dict[str, float] | None = None):
        self.delay = delay
        #: Amplitude per voice id, for tests of loudness handling (default 0.2).
        self.levels = levels or {}

    def prepare(self, voice: Voice) -> Any:
        return 110.0 + (zlib.crc32(voice.id.encode()) % 24) * 15.0, self.levels.get(voice.id, 0.2)

    def synthesize(self, text: str, state: Any, *, speed: float = 1.0,
                   cancel: threading.Event | None = None, language: str = "en",
                   background: bool = False) -> Iterator[np.ndarray]:
        seconds = max(0.25, len(text) * 0.06 / max(speed, 0.1))
        t = np.arange(int(seconds * self.sample_rate), dtype=np.float32) / self.sample_rate
        pitch, level = state
        wave = level * np.sin(2 * np.pi * pitch * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3.0 * t))
        wave = wave.astype(np.float32)
        # Like a real engine: a slice at a time, the delay spread over them.
        step = int(0.25 * self.sample_rate)
        pieces = [wave[i : i + step] for i in range(0, len(wave), step)]
        for piece in pieces:
            if self.delay:
                time.sleep(self.delay / len(pieces))
            if cancel is not None and cancel.is_set():
                return
            yield piece
