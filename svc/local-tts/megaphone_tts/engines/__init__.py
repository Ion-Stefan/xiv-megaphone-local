"""Engine registry."""

from __future__ import annotations

import logging

from .base import Engine

log = logging.getLogger("megaphone.engines")

__all__ = ["Engine", "load_engine"]


def load_engine(settings) -> Engine:
    """`auto` picks the real model when its weights are present."""
    name = settings.engine.lower()
    if name == "auto":
        have = (settings.models_dir / "zonos3-hf" / "model.safetensors").exists()
        if not have:
            raise FileNotFoundError(
                f"no model under {settings.models_dir}; run tools/fetch_models.py "
                "(or set MEGAPHONE_ENGINE=tone to exercise the server without one)"
            )
        name = "zonos3"
    if name == "zonos3":
        from .zonos3 import Zonos3Engine
        return Zonos3Engine(settings)
    if name == "tone":
        from .tone import ToneEngine
        return ToneEngine()
    raise ValueError(f"unknown engine {settings.engine!r}")
