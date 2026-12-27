"""Synthesis scheduling: lines in, PCM blocks out, as early as possible.

One worker thread owns the model (inference is serialised on the GPU anyway).
It always serves the line that has produced *no* audio yet first, newest
first, because that is the line someone is waiting to hear; lines that are
already playing only need to stay ahead of playback, which is easy at many
times real time. Cancelling a line (the player clicked through the dialogue)
takes effect at the next block boundary.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import threading
import time
import uuid
from collections import OrderedDict, deque
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from . import audio
from .engines.base import Engine
from .voices import Voice

log = logging.getLogger("megaphone.streams")


@dataclass
class Line:
    """One dialogue line being (or already) synthesised."""
    id: str
    units: list[str]
    voice: Voice
    speed: float
    key: str
    sample_rate: int
    language: str = "en"
    created: float = field(default_factory=time.perf_counter)
    blocks: list[np.ndarray] = field(default_factory=list)      # int16 mono
    done: bool = False
    error: str | None = None
    cached: bool = False
    cancel: threading.Event = field(default_factory=threading.Event)
    readers: int = 0
    fetched: bool = False
    next_unit: int = 0
    #: Loudness of the line as it was sent, in LUFS (None for one too short to measure).
    lufs: float | None = None
    # timings (seconds, relative to ``created``)
    t_first_audio: float | None = None
    t_done: float | None = None
    synth_seconds: float = 0.0
    _loop: asyncio.AbstractEventLoop | None = None
    _wake: asyncio.Event | None = None

    # -- producer side (worker thread) -------------------------------------
    def _push(self, block: np.ndarray | None) -> None:
        if block is not None and len(block):
            if self.t_first_audio is None:
                self.t_first_audio = time.perf_counter() - self.created
            self.blocks.append(block)
        self._notify()

    def _finish(self, error: str | None = None) -> None:
        self.error = error
        self.done = True
        self.t_done = time.perf_counter() - self.created
        self._notify()

    def _notify(self) -> None:
        if self._loop is not None and self._wake is not None:
            try:
                self._loop.call_soon_threadsafe(self._wake.set)
            except RuntimeError:
                pass  # loop closed during shutdown

    # -- consumer side (event loop) ----------------------------------------
    async def read(self) -> AsyncIterator[np.ndarray]:
        """Yield blocks as they are produced; replays from the start."""
        assert self._wake is not None
        i = 0
        while True:
            while i < len(self.blocks):
                yield self.blocks[i]
                i += 1
            if self.done or self.cancel.is_set():
                # Blocks may have landed between the drain and this check.
                while i < len(self.blocks):
                    yield self.blocks[i]
                    i += 1
                return
            self._wake.clear()
            if i < len(self.blocks) or self.done:
                continue
            await self._wake.wait()

    @property
    def audio_seconds(self) -> float:
        return sum(len(b) for b in self.blocks) / self.sample_rate


class PcmCache:
    """Finished lines, kept for instant replay (RAM LRU + optional FLAC on disk)."""

    def __init__(self, max_mb: int, disk_dir: Path | None, sample_rate: int):
        self.max_bytes = max_mb * 1024 * 1024
        self.disk_dir = disk_dir
        self.sample_rate = sample_rate
        self._ram: OrderedDict[str, np.ndarray] = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()
        if disk_dir is not None:
            disk_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        assert self.disk_dir is not None
        return self.disk_dir / key[:2] / f"{key}.flac"

    def get(self, key: str) -> np.ndarray | None:
        with self._lock:
            pcm = self._ram.get(key)
            if pcm is not None:
                self._ram.move_to_end(key)
                return pcm
        if self.disk_dir is not None:
            p = self._path(key)
            if p.exists():
                try:
                    import soundfile as sf
                    pcm, sr = sf.read(p, dtype="int16")
                    if sr == self.sample_rate:
                        self._remember(key, pcm)
                        return pcm
                except Exception as e:  # a corrupt cache entry must never break playback
                    log.warning("ignoring unreadable cache file %s: %s", p, e)
        return None

    def _remember(self, key: str, pcm: np.ndarray) -> None:
        with self._lock:
            if key in self._ram:
                return
            self._ram[key] = pcm
            self._bytes += pcm.nbytes
            while self._bytes > self.max_bytes and len(self._ram) > 1:
                _, old = self._ram.popitem(last=False)
                self._bytes -= old.nbytes

    def put(self, key: str, pcm: np.ndarray) -> None:
        self._remember(key, pcm)
        if self.disk_dir is not None:
            threading.Thread(target=self._write, args=(key, pcm), daemon=True).start()

    def _write(self, key: str, pcm: np.ndarray) -> None:
        try:
            import soundfile as sf
            p = self._path(key)
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            sf.write(tmp, pcm, self.sample_rate, format="FLAC", subtype="PCM_16")
            tmp.replace(p)
        except Exception as e:
            log.warning("could not write cache entry %s: %s", key, e)

    def stats(self) -> dict:
        with self._lock:
            return {"entries": len(self._ram), "mb": round(self._bytes / 2**20, 1)}


class Synthesizer:
    """Owns the engine, the voice states, the worker thread and the cache."""

    def __init__(self, engine: Engine, *, cache_mb: int = 128, cache_dir: Path | None = None,
                 target_lufs: float = -21.0, stream_ttl: float = 30.0):
        self.engine = engine
        self.sr = engine.sample_rate
        self.target_lufs = target_lufs
        self.stream_ttl = stream_ttl
        self.cache = PcmCache(cache_mb, cache_dir, self.sr)
        self.lines: dict[str, Line] = {}
        self._pending: list[Line] = []
        self._cv = threading.Condition()
        self._states: dict[str, Any] = {}
        # How loud the model speaks in each voice (LUFS, and how many takes that rests
        # on), kept across restarts.
        self._levels_path = cache_dir / "voice-levels.json" if cache_dir is not None else None
        self._levels_lock = threading.Lock()
        self._levels: dict[str, tuple[float, int]] = self._load_levels()
        self._background: threading.Event | None = None      # stops background work when a line comes in
        self._state_lock = threading.Lock()
        self._stop = False
        self._working = False
        self.history: deque[dict] = deque(maxlen=500)
        self._thread = threading.Thread(target=self._run, name="synth", daemon=True)
        self._thread.start()

    # ----------------------------------------------------------- loudness
    #
    # Voices differ by up to 8 dB in how loud the model speaks in them, and takes in
    # one voice by another decibel or two. Every line is brought to `target_lufs`:
    # its gain starts from the voice's measured level and is then steered by the
    # line's own loudness as that becomes known (`audio.Leveller`).

    #: Spoken once per voice, in the background, to measure its level before its first line.
    CALIBRATION = (
        "Well met, traveller. The road ahead is long, so let us be on our way.",
        "Have you heard the news from the city? They say the gates were closed at dawn.",
        "I would not go down there if I were you! Nothing good ever came out of that cave.",
    )
    TYPICAL_LUFS = -20.0      # assumed for a voice while nothing at all has been measured

    @staticmethod
    def _level_key(voice: Voice) -> str:
        return f"{voice.id}|{voice.path.name}"      # a new clip for a voice starts afresh

    def _load_levels(self) -> dict[str, tuple[float, int]]:
        try:
            data = json.loads(self._levels_path.read_text("utf-8")) if self._levels_path else {}
            return {str(k): (float(v[0]), int(v[1])) for k, v in data.items() if -60.0 < float(v[0]) < 0.0}
        except (OSError, ValueError, TypeError, IndexError, KeyError):
            return {}

    def _save_levels(self) -> None:
        if self._levels_path is None:
            return
        try:
            self._levels_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._levels_path.with_suffix(".tmp")
            data = {k: [round(v, 2), n] for k, (v, n) in sorted(self._levels.items())}
            tmp.write_text(json.dumps(data, indent=0), "utf-8")
            tmp.replace(self._levels_path)
        except OSError:
            log.debug("could not save voice levels", exc_info=True)

    def forget(self, voice_id: str) -> None:
        """Drops what is known about a voice whose clip has changed."""
        with self._state_lock:
            self._states.pop(voice_id, None)
        with self._levels_lock:
            for key in [k for k in self._levels if k.split("|")[0] == voice_id]:
                del self._levels[key]
            self._save_levels()

    def has_level(self, voice: Voice) -> bool:
        return self._level_key(voice) in self._levels

    def voice_level(self, voice: Voice) -> float:
        """How loud the model speaks in ``voice``, in LUFS; the usual of the others if it is new."""
        with self._levels_lock:
            known = self._levels.get(self._level_key(voice))
            if known is not None:
                return known[0]
            if self._levels:
                return float(np.median([v for v, _ in self._levels.values()]))
        return self.TYPICAL_LUFS

    def _learn_level(self, voice: Voice, lufs: float | None, takes: int = 1) -> None:
        """Folds a measured take into what is known about the voice (a mean of the last few)."""
        if lufs is None:
            return
        key = self._level_key(voice)
        with self._levels_lock:
            old = self._levels.get(key)
            if old is None:
                self._levels[key] = (lufs, takes)
            else:
                n = min(old[1], 8)
                self._levels[key] = ((old[0] * n + lufs * takes) / (n + takes), old[1] + takes)
            self._save_levels()

    def calibrate(self, voice: Voice, *, background: bool = True) -> bool:
        """Measures how loud the model speaks in ``voice``, unless that is known already.

        In the ``background`` it gives way to lines: False means it was interrupted
        (or the engine is in use) and should be tried again later.
        """
        if self.has_level(voice):
            return True
        state = self.voice_state(voice)
        meter = audio.LoudnessMeter(self.sr)
        stop = threading.Event()
        try:
            for text in self.CALIBRATION:
                if background:
                    self._background = stop
                    if self.busy or self._stop:
                        return False
                for pcm in self.engine.synthesize(text, state, cancel=stop, background=background):
                    meter.add(np.asarray(pcm, dtype=np.float32).reshape(-1))
                if stop.is_set():
                    return False
        finally:
            self._background = None
        self._learn_level(voice, meter.value(), takes=len(self.CALIBRATION))
        return True

    # ------------------------------------------------------------- voices
    def voice_state(self, voice: Voice) -> Any:
        with self._state_lock:
            if voice.id not in self._states:
                t0 = time.perf_counter()
                self._states[voice.id] = self.engine.prepare(voice)
                log.debug("prepared voice %s in %.0f ms", voice.id, (time.perf_counter() - t0) * 1000)
            return self._states[voice.id]

    @property
    def busy(self) -> bool:
        """True while a line is queued or being synthesised."""
        return bool(self._pending) or self._working

    def is_prepared(self, voice: Voice) -> bool:
        return voice.id in self._states

    # ------------------------------------------------------------- submit
    def key_for(self, text: str, voice: Voice, speed: float, language: str = "en") -> str:
        try:
            stamp = int(voice.path.stat().st_mtime)
        except OSError:
            stamp = 0
        # "take4": a line can no longer end at a pause inside it; older renderings, some of
        # them cut short, are not reused.
        raw = f"take4|{self.engine.name}|{self.sr}|{voice.path}|{stamp}|{speed:.2f}|{language}|{text}"
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()

    def submit(self, units: list[str], voice: Voice, speed: float = 1.0, language: str = "en") -> Line:
        """Queue a line. Must be called from the event loop thread."""
        loop = asyncio.get_running_loop()
        text = " ".join(units)
        key = self.key_for(text, voice, speed, language)
        line = Line(id=uuid.uuid4().hex, units=units, voice=voice, speed=speed, key=key,
                    sample_rate=self.sr, language=language)
        line._loop, line._wake = loop, asyncio.Event()
        self._expire()
        self.lines[line.id] = line

        cached = self.cache.get(key) if units else None
        if cached is not None:
            line.cached = True
            line.blocks.append(cached)
            line.t_first_audio = time.perf_counter() - line.created
            line._finish()
            self._record(line)
            return line
        if not units:
            # Nothing speakable: a blip of silence so players still get a clean "ended".
            line.blocks.append(np.zeros(int(0.15 * self.sr), dtype=np.int16))
            line.t_first_audio = 0.0
            line._finish()
            return line
        with self._cv:
            self._pending.append(line)
            self._cv.notify()
        background = self._background
        if background is not None:
            background.set()                 # whatever runs in the background makes way
        return line

    def cancel(self, line_id: str) -> bool:
        line = self.lines.get(line_id)
        if line is None:
            return False
        line.cancel.set()
        line._notify()
        with self._cv:
            self._cv.notify()
        return True

    def _expire(self) -> None:
        now = time.perf_counter()
        for lid in [k for k, l in self.lines.items()
                    if l.readers == 0 and now - l.created > self.stream_ttl]:
            line = self.lines.pop(lid)
            if not line.done:
                line.cancel.set()  # nobody ever came for it

    # ------------------------------------------------------------- worker
    def _next(self) -> Line | None:
        self._pending = [l for l in self._pending if not l.cancel.is_set() and not l.done]
        if not self._pending:
            return None
        fresh = [l for l in self._pending if l.next_unit == 0]
        if fresh:
            return max(fresh, key=lambda l: l.created)      # newest waiting line first
        return min(self._pending, key=lambda l: l.created)   # then keep older lines fed

    def _run(self) -> None:
        while True:
            with self._cv:
                line = self._next()
                while line is None and not self._stop:
                    self._cv.wait(timeout=1.0)
                    line = self._next()
                if self._stop:
                    return
            assert line is not None
            self._working = True
            try:
                self._synth_unit(line)
            except Exception as e:  # keep the worker alive whatever the model does
                log.exception("synthesis failed for line %s", line.id)
                line._finish(error=f"{type(e).__name__}: {e}")
                self._record(line)
            finally:
                self._working = False

    def _synth_unit(self, line: Line) -> None:
        """Synthesises the line's next unit, passing audio on the moment it is audible.

        Nothing is delayed for look-ahead: a block is sent up to the end of its
        last audible sample, and only the silence after that is kept back, to be
        sent when more speech follows it or dropped when the unit ends there.
        The silence before the first sound is dropped, since it is pure delay.
        """
        idx = line.next_unit
        unit = line.units[idx]
        last = idx == len(line.units) - 1
        state = self.voice_state(line.voice)
        sr = self.sr
        t0 = time.perf_counter()
        started = False                              # has any sound been sent for this unit?
        held = np.zeros(0, dtype=np.float32)         # trailing silence not yet sent
        keep = int(0.04 * sr)                        # natural decay kept after the last sound
        start_db = float(np.clip(self.target_lufs - self.voice_level(line.voice), -18.0, 18.0))
        leveller = audio.Leveller(sr, self.target_lufs, start_db)
        for pcm in self.engine.synthesize(unit, state, speed=line.speed, cancel=line.cancel,
                                          language=line.language):
            if line.cancel.is_set():
                break
            pcm = np.asarray(pcm, dtype=np.float32).reshape(-1)
            if not self.engine.streaming:
                held = np.concatenate([held, pcm])
                continue
            buf = np.concatenate([held, pcm]) if len(held) else pcm
            span = audio.audible(buf, sr)
            if span is None:
                held = buf if started else held[:0]
                continue
            a, b = span
            if not started:
                buf, b = buf[max(0, a - int(0.008 * sr)):], b - max(0, a - int(0.008 * sr))
            cut = min(len(buf), b + keep)
            out, held = buf[:cut], buf[cut:]
            out = leveller.apply(out)
            if not started:
                n = min(len(out), int(0.003 * sr))
                out[:n] *= np.linspace(0.0, 1.0, n, dtype=np.float32)
                started = True
            line._push(audio.to_int16(audio.soften(out)))
        if line.cancel.is_set():
            line._finish()
            self._record(line)
            return
        if not self.engine.streaming and len(held):
            # The whole unit is here before any of it is sent: level it exactly.
            whole = audio.fade(audio.trim(held, sr), sr)
            leveller.meter.add(whole)
            heard_at = leveller.meter.value()
            gain_db = start_db if heard_at is None else float(np.clip(self.target_lufs - heard_at, -18.0, 18.0))
            line._push(audio.to_int16(audio.soften(whole * np.float32(10 ** (gain_db / 20)))))
            started = True
        if started:
            line._push(np.zeros(int(audio.pause_after(unit, last=last) * sr), dtype=np.int16))
            if leveller.meter.seconds >= 1.0:        # enough speech to say something about the voice
                self._learn_level(line.voice, leveller.meter.value())
        else:
            log.warning("engine produced no audio for %r", unit)
        line.synth_seconds += time.perf_counter() - t0
        line.next_unit += 1
        if last:
            if line.blocks:
                whole = np.concatenate(line.blocks)
                line.lufs = audio.loudness(whole.astype(np.float32) / 32768.0, sr)
                if line.lufs is not None:
                    # What is kept for next time can be put exactly on target.
                    fix = float(np.clip(self.target_lufs - line.lufs, -4.0, 4.0))
                    if abs(fix) > 0.2:
                        scaled = whole.astype(np.float32) * np.float32(10 ** (fix / 20) / 32768.0)
                        whole = audio.to_int16(audio.soften(scaled))
                self.cache.put(line.key, whole)
            line._finish()
            self._record(line)

    # ------------------------------------------------------------ metrics
    def _record(self, line: Line) -> None:
        dur = line.audio_seconds
        rec = {
            "id": line.id, "voice": line.voice.id, "chars": sum(map(len, line.units)),
            "units": len(line.units), "cached": line.cached, "cancelled": line.cancel.is_set(),
            "error": line.error,
            "ttfa_ms": None if line.t_first_audio is None else round(line.t_first_audio * 1000, 1),
            "total_ms": None if line.t_done is None else round(line.t_done * 1000, 1),
            "audio_s": round(dur, 2),
            "lufs": None if line.lufs is None else round(line.lufs, 1),
            "rtf": round(line.synth_seconds / dur, 4) if dur > 0 and not line.cached else None,
        }
        self.history.append(rec)
        log.info("line %s voice=%s chars=%d ttfa=%sms total=%sms audio=%.2fs rtf=%s%s%s",
                 line.id[:8], rec["voice"], rec["chars"], rec["ttfa_ms"], rec["total_ms"], dur,
                 rec["rtf"], " cached" if line.cached else "", " CANCELLED" if rec["cancelled"] else "")

    def metrics(self) -> dict:
        done = [r for r in self.history if not r["cached"] and not r["cancelled"] and r["ttfa_ms"] is not None]

        def pct(vals: list[float], p: float) -> float | None:
            if not vals:
                return None
            vals = sorted(vals)
            return vals[min(len(vals) - 1, int(round(p * (len(vals) - 1))))]

        ttfa = [r["ttfa_ms"] for r in done]
        rtf = [r["rtf"] for r in done if r["rtf"] is not None]
        return {
            "lines": len(self.history), "synthesised": len(done),
            "cache_hits": sum(1 for r in self.history if r["cached"]),
            "cancelled": sum(1 for r in self.history if r["cancelled"]),
            "ttfa_ms": {"p50": pct(ttfa, 0.5), "p95": pct(ttfa, 0.95), "max": max(ttfa) if ttfa else None},
            "rtf": {"p50": pct(rtf, 0.5), "p95": pct(rtf, 0.95)},
            "realtime_x": round(1 / pct(rtf, 0.5), 1) if rtf and pct(rtf, 0.5) else None,
            "cache": self.cache.stats(), "voices_prepared": len(self._states),
            "recent": list(self.history)[-20:],
        }

    def shutdown(self) -> None:
        with self._cv:
            self._stop = True
            self._cv.notify_all()
