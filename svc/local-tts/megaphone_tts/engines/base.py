"""Engine contract: everything model-specific lives behind this."""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from collections.abc import Iterator
from typing import Any

import numpy as np

from ..voices import Voice


class Engine(ABC):
    """A zero-shot voice-cloning synthesiser.

    ``prepare`` turns a reference clip into whatever the model conditions on
    (prompt features, speaker embedding, ...). It is called once per voice and
    the result is cached, so per-request work is synthesis only.
    """

    name: str = "engine"
    sample_rate: int = 24000
    #: True when ``synthesize`` yields audio before the unit is finished.
    streaming: bool = False

    @abstractmethod
    def prepare(self, voice: Voice) -> Any:
        """Encode a reference voice once. May be slow."""

    @abstractmethod
    def synthesize(self, text: str, state: Any, *, speed: float = 1.0,
                   cancel: threading.Event | None = None, language: str = "en",
                   background: bool = False) -> Iterator[np.ndarray]:
        """Yield mono float32 PCM blocks in [-1, 1] at ``sample_rate``.

        ``background`` marks work nobody is waiting for: the engine should then look
        at ``cancel`` as often as it can, so a real line is never kept waiting.
        """

    def prime(self, state: Any) -> bool:
        """Do any per-voice work ahead of time. False = interrupted, try again later."""
        return True

    def builtin_voices(self) -> dict[str, dict]:
        """Voices shipped with the model, usable as stand-ins: name -> {"path", "gender", ...}."""
        return {}

    def warmup(self, state: Any) -> None:
        """Run one throwaway synthesis so the first real request is fast."""
        for _ in self.synthesize("Warming up the voice.", state):
            pass

    def info(self) -> dict:
        return {"name": self.name, "sample_rate": self.sample_rate, "streaming": self.streaming}
