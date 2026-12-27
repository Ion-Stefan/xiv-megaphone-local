"""ZONOS3-Mini: streaming zero-shot voice cloning on the local GPU.

Pipeline for one text unit:

    text -> spoken form -> tokens                          (CPU, < 1 ms)
    [speaker][conditions][bos] text [eos] + 3 silence frames  -> language model
    language model -> one audio frame (10 codes) per step, 15 frames per second
    codec decoder -> 44.1 kHz waveform, decoded in growing slices as frames arrive

A voice is its reference clip as codec frames (made once, offline, by
tools/encode_voices.py) placed in front of the prompt, or, for a clip that has
not been encoded, a 192-number speaker embedding. Neither needs a transcript.

Latency notes
  * The language model runs as CUDA graphs (see zonos3_lm.py).
  * The model opens every unit with about a quarter of a second of silence
    (measured: speech starts in the 5th to 7th frame). The first slice is
    therefore decoded when `first_frames` (6) frames exist, which is the
    earliest moment anything audible can be complete; if it is still silent,
    the next slices come every two frames until sound appears. After that
    slices double in size, so the stream stays ahead of playback while the
    decoder is called only a handful of times per sentence.
  * The prompt prefix of each voice (reference frames + condition tokens) is
    processed once; the model state after it is kept on the GPU for recent
    voices and on disk for all of them.
  * Very short lines are generated completely before any of them is played, so
    one that does not end where its text does can be redone (see `synthesize`).
"""

from __future__ import annotations

import bisect
import hashlib
import json
import logging
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import torch

from ..voices import Voice
from .base import Engine
from .zonos3_lm import LeanLM

log = logging.getLogger("megaphone.zonos3")

#: The model's speaking-rate condition is a clip's text bytes per second over the
#: *whole* clip, its lead-in and tail included. Left to itself the model speaks about
#: 13 bytes per second and every take carries about half a second of such overhead,
#: so a requested speed applies to the speech only. Asking a ten-word sentence for
#: "15 bytes per second overall" would otherwise make the words themselves race.
SPEECH_RATE = 13.0
RATE_OVERHEAD = 0.5
#: Bytes of letters per second that no voice reaches at normal speed: a line that
#: ends sooner than this allows was cut short (see `_least_frames`).
LEAST_RATE = 20.0
#: The reference decoder is causal except for the overlap-add tail of its
#: inverse STFT: the last ~1,100 samples of a slice change once the next
#: frame is known. They are held back until then.
TAIL_HOLD = 1280


@dataclass
class VoiceState:
    voice_id: str
    embedding: torch.Tensor          # (192,) float32, CPU
    token: torch.Tensor              # (1, hidden) on the model device
    #: Delayed codec frames of the reference clip, when it has been encoded. Prompting
    #: with these instead of the embedding keeps the model on script far better for
    #: very short lines (it otherwise tends to keep talking after the text ends).
    frames: torch.Tensor | None = None
    digest: str = ""                 # identifies `frames`, for the saved prompt state


class Zonos3Engine(Engine):
    name = "zonos3"
    sample_rate = 44100
    streaming = True

    def __init__(self, settings) -> None:
        import tokenizers

        self.settings = settings
        self.model_dir = Path(settings.models_dir) / "zonos3-hf"
        self.codec_dir = Path(settings.models_dir) / "zac-1"
        for needed in (self.model_dir / "model.safetensors", self.codec_dir / "model.safetensors"):
            if not needed.exists():
                raise FileNotFoundError(f"{needed} is missing; run tools/fetch_models.py")
        want = settings.device.lower()
        if want == "cpu" or not torch.cuda.is_available():
            if want == "cuda":
                raise RuntimeError("MEGAPHONE_DEVICE=cuda but CUDA is not available")
            self.device = torch.device("cpu")
        else:
            self.device = torch.device("cuda")

        t0 = time.perf_counter()
        self.tok = tokenizers.Tokenizer.from_file(str(self.model_dir / "tokenizer.json"))
        proc = json.loads((self.model_dir / "processor_config.json").read_text())
        self.condition_edges: dict[str, list[float]] = proc["condition_edges"]
        self.condition_names: list[str] = list(proc["condition_names"])
        self.headroom = 10.0 ** (-float(proc.get("headroom_db", 3.0)) / 20.0)
        self.knee = 10.0 ** (float(proc.get("output_limit_dbfs", -1.0)) / 20.0)
        self.bos_token = self._id("<|zonos_bos|>")
        self.eos_token = self._id("<|zonos_eos|>")

        self.lm = LeanLM(self.model_dir, self.device, max_positions=settings.zonos_max_positions,
                         max_frames=settings.zonos_max_frames)
        self.lm.compile()                      # plain CUDA graphs: ready in a fraction of a second
        self.optimizing = False
        self.optimize_seconds: float | None = None
        self.optimize_error: str | None = None
        self.frame_rate = 15.0
        self.codebooks = self.lm.n_codebooks
        self.prefill_frames = 3
        self.prefill = self.lm.silence_prefill(self.prefill_frames)            # delayed, CPU
        self.prefill_embeds = self.lm.embed_frames(self.prefill[:-1])          # all but the last
        self.first_frames = max(1, int(settings.zonos_first_frames))
        self.max_slice = max(self.first_frames, int(settings.zonos_max_slice_frames))
        self.context_frames = int(settings.zonos_context_frames)

        import logging as _logging

        from transformers.models.zac.modeling_zac import ZacModel
        from transformers.utils import logging as hf_logging

        hf_logging.set_verbosity_error()
        hf_logging.disable_progress_bar()
        _logging.getLogger("transformers").setLevel(_logging.ERROR)
        # Only the decoder half: the encoder (4.5 GB) is never needed, voices are speaker embeddings.
        self.codec = ZacModel.from_pretrained(str(self.codec_dir), encoder_config=None).to(self.device).eval()
        self.hop = int(self.codec.config.hop_length)
        self.sample_rate = int(self.codec.config.sampling_rate)

        self._lock = threading.Lock()
        self.voice_mode = str(settings.zonos_voice_mode).lower()
        self.rate = settings.zonos_rate
        self._speaker_encoder = None
        self._warned_unencoded = False
        self._features = None
        self._urgent = threading.Event()       # a line is waiting for the model
        self._prefix: OrderedDict[str, dict] = OrderedDict()   # voice -> prompt state, on the GPU
        self._prefix_max = 48
        self.embed_cache = Path(settings.cache_dir) / "zonos3-voices"
        self.prefix_dir = Path(settings.cache_dir) / "zonos3-prefix"
        weights = (self.model_dir / "model.safetensors").stat()
        self._model_tag = f"{weights.st_size}:{weights.st_mtime_ns}"
        self.guard_bytes = int(settings.zonos_guard_bytes)
        self.guard_tries = max(1, int(settings.zonos_guard_tries))
        self.silence = np.asarray(self.lm.silence_frame, dtype=np.int64)
        self.seed = settings.zonos_seed
        self.load_seconds = time.perf_counter() - t0
        log.info("zonos3 ready on %s in %.1f s (graphs=%s)", self.device, self.load_seconds,
                 self.lm.graph_gen is not None)
        self._dec_graphs: dict[int, tuple] = {}
        self._dec_sizes: list[int] = []
        mode = str(settings.zonos_compile).lower()
        if self.device.type == "cuda":
            self._capture_decoder_slices()
            if mode in ("background", "bg"):
                threading.Thread(target=self._optimize, name="zonos3-compile", daemon=True).start()
            elif mode not in ("0", "off", "false", "no"):
                self._optimize()

    def _optimize(self) -> None:
        """Builds a compiled twin of the language model and swaps it in when it is ready."""
        self.optimizing = True
        t0 = time.perf_counter()
        try:
            twin = self.lm.shadow()
            twin.compile(optimize=True)
            with self._lock:
                self.lm = twin
            self.optimize_seconds = time.perf_counter() - t0
            log.info("zonos3 switched to the compiled model after %.1f s", self.optimize_seconds)
        except Exception as e:  # the plain graphs keep serving
            self.optimize_error = f"{type(e).__name__}: {e}"[:300]
            log.warning("could not compile the model, staying on plain CUDA graphs: %s", self.optimize_error)
        finally:
            self.optimizing = False

    # ----------------------------------------------------------------- voices

    def _id(self, token: str) -> int:
        tid = self.tok.token_to_id(token)
        if tid is None:
            raise KeyError(f"tokenizer has no {token}")
        return tid

    def builtin_voices(self) -> dict[str, dict]:
        """The stand-in voices shipped with the checkpoint: name -> {path, gender, language, style}."""
        vdir = self.model_dir / "voices"
        try:
            meta = json.loads((vdir / "voices.json").read_text())
        except (OSError, ValueError):
            meta = {}
        out = {}
        for path in sorted(vdir.glob("*.safetensors")):
            info = dict(meta.get(path.stem, {}))
            out[path.stem] = {"path": path, "gender": info.get("gender"),
                              "language": info.get("language"), "style": info.get("style")}
        return out

    def _load_speaker_encoder(self):
        if self._speaker_encoder is None:
            from safetensors import safe_open
            from transformers import AutoModel
            from transformers.models.zonos3_mini.configuration_zonos3_mini import Zonos3MiniConfig
            from transformers.models.zonos3_mini.feature_extraction_zonos3_mini import Zonos3MiniFeatureExtractor

            cfg = Zonos3MiniConfig.from_pretrained(str(self.model_dir))
            enc = AutoModel.from_config(cfg.speaker_encoder_config, dtype=torch.float32)
            state = {}
            with safe_open(str(self.model_dir / "model.safetensors"), framework="pt") as st:
                for key in st.keys():
                    for prefix in ("speaker_encoder.", "model.speaker_encoder."):
                        if key.startswith(prefix):
                            state[key[len(prefix):]] = st.get_tensor(key).float()
            enc.load_state_dict(state, strict=True)
            proc = json.loads((self.model_dir / "processor_config.json").read_text())
            fe = {k: v for k, v in proc["feature_extractor"].items() if k != "feature_extractor_type"}
            self._features = Zonos3MiniFeatureExtractor(**fe)
            self._speaker_encoder = enc.eval()   # CPU: it runs once per voice and must not disturb synthesis
        return self._speaker_encoder, self._features

    def embed_clip(self, path: Path) -> torch.Tensor:
        """Speaker embedding (192,) of an audio file."""
        import soundfile as sf
        import torchaudio.functional as AF

        wav, sr = sf.read(str(path), dtype="float32", always_2d=True)
        mono = torch.from_numpy(wav.mean(axis=1))
        enc, fe = self._load_speaker_encoder()
        if sr != fe.sampling_rate:
            mono = AF.resample(mono, sr, fe.sampling_rate)
        peak = float(mono.abs().max())
        if peak > 0:
            mono = mono * (0.9 / peak)
        with torch.no_grad():
            feats = fe(mono.numpy(), sampling_rate=fe.sampling_rate, return_tensors="pt")
            out = enc(feats["input_features"], input_features_mask=feats["input_features_mask"])
        return out.speaker_embeddings[0].float()

    def prepare(self, voice: Voice) -> VoiceState:
        path = Path(voice.path)
        frames = None
        if path.suffix == ".safetensors":
            from safetensors.torch import load_file

            data = load_file(str(path))
            emb = data["embedding"].float()
            if "codes" in data:
                frames = self._delay(data["codes"].long())
        else:
            from ..voices import encoded_path

            enc = encoded_path(path)
            if enc.exists() and enc.stat().st_mtime >= path.stat().st_mtime:
                from safetensors.torch import load_file

                data = load_file(str(enc))
                emb = data["embedding"].float()
                frames = self._delay(data["codes"].long())
            else:
                # Not encoded yet (tools/encode_voices.py): fall back to the speaker embedding alone.
                if not self._warned_unencoded:
                    self._warned_unencoded = True
                    log.warning("%s has no encoded reference; run tools/encode_voices.py for best results", path.name)
                st = path.stat()
                key = hashlib.sha1(f"{path.resolve()}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()
                cached = self.embed_cache / f"{key}.npy"
                if cached.exists():
                    emb = torch.from_numpy(np.load(cached))
                else:
                    emb = self.embed_clip(path)
                    self.embed_cache.mkdir(parents=True, exist_ok=True)
                    np.save(cached, emb.numpy())
        digest = ""
        if frames is not None:
            digest = hashlib.sha1(self._model_tag.encode() + frames.numpy().tobytes()).hexdigest()
        return VoiceState(voice.id, emb, self.lm.embed_speaker(emb), frames, digest)

    def _delay(self, codes: torch.Tensor, max_frames: int = 900) -> torch.Tensor:
        """Codec codes `(frames, codebooks)` in the model's delay pattern: codebook j one frame later than j-1."""
        codes = codes[:max_frames]
        n, k = codes.shape
        idx = torch.arange(n + k - 1)[:, None] - torch.arange(k)[None]
        rows = codes.gather(0, idx.clamp(0, n - 1))
        return rows.masked_fill((idx < 0) | (idx >= n), self.lm.bos_id)

    # ------------------------------------------------------------------- text

    def _text_ids(self, text: str, language: str) -> list[int]:
        try:
            import zyphra_textnorm

            if zyphra_textnorm.supported(language):
                text = zyphra_textnorm.normalize(text, language)
        except Exception:  # normalisation is a nicety; never fail a line over it
            log.debug("text normalisation failed", exc_info=True)
        return self.tok.encode(text, add_special_tokens=False).ids

    def _least_frames(self, text: str, speed: float) -> int:
        """Frames below which `text` cannot have been spoken in full.

        The model now and then takes a pause inside a line, mostly at "...", for its
        end, and the rest was lost (measured: 3 of 96 lines with dots, 1 of 211
        without). It is not allowed to end the audio before this many frames.
        Lines spoken in full never went above 16 bytes per second at normal speed.
        """
        spoken = len(re.sub(r"[^\w\s]", "", text).encode("utf-8"))
        return int(self.frame_rate * spoken / (LEAST_RATE * max(1.0, speed)))

    def _speaking_rate(self, speed: float, nbytes: int) -> float | None:
        """Value of the model's speaking-rate condition for `nbytes` of text at `speed`."""
        if self.rate:
            return self.rate * speed
        if abs(speed - 1.0) < 0.03:
            return None                   # the voice's own pace
        return nbytes / (nbytes / (SPEECH_RATE * speed) + RATE_OVERHEAD)

    def _condition_ids(self, speed: float, nbytes: int = 80) -> tuple[int, ...]:
        values: dict[str, float | None] = {
            "loudness": self.settings.zonos_loudness,
            "fmax": self.settings.zonos_fmax,
            "speaking_rate": self._speaking_rate(speed, nbytes),
        }
        ids = []
        for name in self.condition_names:
            value = values.get(name)
            if value is None:
                ids.append(self._id(f"<|{name}_unknown|>"))
            else:
                bucket = bisect.bisect_right(self.condition_edges[name], float(value))
                ids.append(self._id(f"<|{name}_{bucket}|>"))
        return tuple(ids)

    def forget_prefixes(self) -> None:
        """Drops the per-voice prompt states held in memory (after changing how voices are prompted)."""
        with self._lock:
            self._prefix.clear()

    def _uses_codes(self, state: VoiceState) -> bool:
        return state.frames is not None and self.voice_mode != "embedding"

    def _voice_file(self, state: VoiceState) -> Path:
        return self.prefix_dir / f"{state.digest}.safetensors"

    def _load_voice_prefix(self, state: VoiceState) -> dict | None:
        path = self._voice_file(state)
        if not path.exists():
            return None
        try:
            from safetensors.torch import load_file

            data = load_file(str(path), device=str(self.device))
            n = len(self.lm.layers)
            return {"pos": int(data["pos"].item()), "layers": [(data[f"a{i}"], data[f"b{i}"]) for i in range(n)]}
        except Exception as e:  # a damaged file only costs a recompute
            log.warning("ignoring unreadable prompt state %s: %s", path.name, e)
            return None

    def _save_voice_prefix(self, state: VoiceState, snap: dict) -> None:
        tensors = {"pos": torch.tensor([snap["pos"]])}
        for i, (a, b) in enumerate(snap["layers"]):
            tensors[f"a{i}"], tensors[f"b{i}"] = a.cpu(), b.cpu()

        def write() -> None:
            try:
                from safetensors.torch import save_file

                self.prefix_dir.mkdir(parents=True, exist_ok=True)
                path = self._voice_file(state)
                tmp = path.with_suffix(".tmp")
                save_file(tensors, str(tmp))
                tmp.replace(path)
            except Exception as e:
                log.warning("could not save the prompt state of %s: %s", state.voice_id, e)

        threading.Thread(target=write, daemon=True).start()

    def prime(self, state: VoiceState) -> bool:
        """Works out a voice's prompt state ahead of time and saves it to disk.

        Meant for a background thread: it gives way (returning False) as soon as
        a line is waiting for the model, so it never delays speech by more than
        a few milliseconds.
        """
        if not self._uses_codes(state) or self._voice_file(state).exists():
            return True
        if self._urgent.is_set():
            return False
        with self._lock:
            lm = self.lm
            lm.reset()
            embeds = lm.embed_frames(state.frames)
            for i in range(0, len(embeds), 16):
                if self._urgent.is_set():
                    return False
                lm.feed(embeds[i : i + 16])
            lm.read(0, 1)                     # wait for the GPU before snapshotting
            snap = lm.snapshot()
        self._save_voice_prefix(state, snap)
        return True

    def _prime(self, state: VoiceState, conds: tuple[int, ...]) -> None:
        """Leaves the model just after `[voice][conditions][bos]`.

        The long part, the voice, is restored from a saved state (GPU memory for the
        voices in use, disk for the rest); the conditions differ from line to line
        and are a handful of steps on top.
        """
        tail = self.lm.embed_text([*conds, self.bos_token])
        if not self._uses_codes(state):
            self.lm.reset()
            self.lm.feed(torch.cat([state.token, tail]))
            return
        key = state.digest or state.voice_id
        snap = self._prefix.get(key)
        if snap is not None:
            self._prefix.move_to_end(key)
        else:
            snap = self._load_voice_prefix(state)
            if snap is None:
                self.lm.reset()
                self.lm.feed(self.lm.embed_frames(state.frames))
                snap = self.lm.snapshot()
                self._save_voice_prefix(state, snap)
            self._prefix[key] = snap
            while len(self._prefix) > self._prefix_max:
                self._prefix.popitem(last=False)
        self.lm.restore(snap)
        self.lm.feed(tail)

    # ------------------------------------------------------------------ audio

    def slice_schedule(self, count: int = 5) -> list[int]:
        """Frame counts whose decoding is captured as a CUDA graph.

        The first slice has exactly the first of these lengths; any other slice
        of the unit's first seconds is decoded with the next size up.
        """
        sizes = {self.prefill_frames + self.first_frames}
        n = 17
        while len(sizes) < count:
            if n > min(sizes):
                sizes.add(n)
            n = 2 * n - 1
        return sorted(sizes)

    def _limit(self, audio: torch.Tensor) -> torch.Tensor:
        """Headroom gain, then the checkpoint's soft limiter."""
        audio = audio.float() * self.headroom
        limited = torch.sign(audio) * (
            self.knee + (1.0 - self.knee) * torch.tanh((audio.abs() - self.knee) / (1.0 - self.knee))
        )
        return torch.where(audio.abs() > self.knee, limited, audio)

    def _capture_decoder_slices(self) -> None:
        """The first slices of a unit always have the same lengths: decode those as CUDA graphs.

        The decoder is ~2,000 small kernels; replayed as a graph a 5-frame
        slice costs a few milliseconds instead of ~25.
        """
        k = self.codebooks
        for n in self.slice_schedule(self.settings.zonos_decoder_graphs):
            try:
                codes = torch.zeros(1, k, n, dtype=torch.long, device=self.device)
                with torch.no_grad():
                    for _ in range(2):
                        self._limit(self.codec.decode(codes).audio_values[0])
                    torch.cuda.synchronize()
                    graph = torch.cuda.CUDAGraph()
                    with torch.cuda.graph(graph):
                        out = self._limit(self.codec.decode(codes).audio_values[0])
                self._dec_graphs[n] = (graph, codes, out)
                self._dec_sizes = sorted(self._dec_graphs)
            except Exception as e:
                log.warning("decoder graph for %d frames not captured (%s); using the plain decoder", n, e)
                break

    def _decode(self, delayed: np.ndarray, lo: int, hi: int, start: int, stop: int) -> np.ndarray:
        """Waveform samples `[start, stop)` of the utterance, decoding real frames `[lo, hi)`."""
        k = self.codebooks
        rows = np.arange(lo, hi)[:, None] + np.arange(k)[None, :]
        codes = delayed[rows, np.arange(k)[None, :]]
        codes = np.minimum(codes, self.lm.codebook_size - 1)
        a, b = start - lo * self.hop, stop - lo * self.hop
        with torch.no_grad():
            if lo == 0 and self._dec_sizes and hi <= self._dec_sizes[-1]:
                # Replay the captured graph of the next size up. The decoder is causal,
                # so the frames of silence that pad the input only touch the overlap-add
                # tail that is held back (or, at the very end, is silence anyway).
                n = self._dec_sizes[bisect.bisect_left(self._dec_sizes, hi)]
                graph, codes_in, out = self._dec_graphs[n]
                if n > hi:
                    codes = np.concatenate([codes, np.broadcast_to(self.silence, (n - hi, k))])
                codes_in.copy_(torch.from_numpy(np.ascontiguousarray(codes.T))[None])
                graph.replay()
                return out[a:b].cpu().numpy()
            codes = torch.from_numpy(np.ascontiguousarray(codes.T))[None]
            audio = self.codec.decode(codes.to(self.device)).audio_values[0]
            return self._limit(audio[a:b]).cpu().numpy()

    _END_OK = ".!?,;:\u2014"

    def _speakable(self, text: str) -> str:
        """Works around two habits of the model with very short inputs.

        Text without closing punctuation is read as unfinished and the model keeps
        talking, so a full stop is added. And the exact line "Thank you." almost
        always runs on (measured: 5 of 6), while "Thank you!" never did.
        """
        text = text.strip()
        core = text.rstrip("\"')]} ")
        if core and core[-1] not in self._END_OK:
            text = core + "." + text[len(core):].rstrip()
            core = core + "."
        if core.lower() in ("thank you.", "thank you"):
            text = core[:-1].rstrip(".") + "!"
        return text

    def synthesize(self, text: str, state: VoiceState, *, speed: float = 1.0,
                   cancel: threading.Event | None = None, language: str = "en",
                   background: bool = False,
                   seed: int | None = None, stats: dict | None = None) -> Iterator[np.ndarray]:
        """Yields the unit's audio in slices as it is generated.

        A `background` call (nobody is listening) works in slices of a few frames and
        stops at the first one after `cancel` is set, so a line that arrives meanwhile
        waits a few tens of milliseconds at most.

        A unit of at most `guard_bytes` bytes is *guarded*: nothing is played until
        the model has produced its end-of-audio mark (a few tens of milliseconds),
        and if that does not come within a generous time for that much text, the
        unit is generated again with different randomness. Longer units stream
        from their first frames.
        """
        k, hop, pre = self.codebooks, self.hop, self.prefill_frames
        t0 = time.perf_counter()
        text = self._speakable(text)
        ids = self._text_ids(text, language)
        if not ids:
            return
        nbytes = len(text.encode("utf-8"))
        conds = self._condition_ids(speed, nbytes)
        guarded = nbytes <= self.guard_bytes
        seed = self.seed if seed is None else seed
        max_slice = 4 if background else self.max_slice
        if not background:
            self._urgent.set()
        with self._lock:
            if not background:
                self._urgent.clear()
            lm = self.lm                  # bound under the lock: the compiled twin may replace it
            self._prime(state, conds)
            room = lm.room() - len(ids) - 1 - pre
            # Never run away on a line the model refuses to end: speech slower than
            # ~5 bytes per second (plus a margin) is treated as a failure to stop.
            # Guarded units get a tighter limit, since they can be redone.
            seconds = nbytes / 7.0 + 1.5 if guarded else nbytes / 5.0 + 3.0
            budget = int(self.frame_rate * seconds / max(0.5, min(speed, 1.0)))
            budget = max(0, min(budget, lm.max_frames - (k - 1), room - (k - 1)))
            if budget < k + 2:
                raise ValueError("text unit too long for the model's context")
            prompt = torch.cat([lm.embed_text([*ids, self.eos_token]), self.prefill_embeds])
            least = min(self._least_frames(text, speed), budget)
            delayed = np.empty((pre + budget + k - 1, k), dtype=np.int64)
            delayed[:pre] = self.prefill.numpy()
            attempt = 0
            while True:
                lm.feed(prompt)
                lm.start(self.prefill[-1], None if seed is None else seed + attempt)
                lm.allow_end(least <= 0)
                gen = 0                       # generated (delayed) frames so far
                end: int | None = None        # real frame index where the audio ends
                emitted = pre * hop           # the silence the prompt ends with is not played
                step = 4 if guarded else self.first_frames
                target = pre + step           # real frames wanted for the next slice
                first = True
                heard = False                 # has a slice with sound in it been sent?
                redo = False
                while True:
                    need = min(target + (k - 1) - pre - gen, budget + (k - 1) - gen)
                    if need > 0:
                        barred = min(max(least - gen, 0), need)     # frames that may not end the audio
                        lm.generate(barred)
                        if 0 < barred and gen + barred >= least:
                            lm.allow_end(True)
                        lm.generate(need - barred)
                        new = lm.read(gen, gen + need).numpy()
                        delayed[pre + gen : pre + gen + need] = new
                        hits = np.argwhere(new == lm.eos_id)
                        if len(hits):
                            # end-of-audio in codebook j of delayed frame i ends the audio at frame i - j
                            cand = int((hits[:, 0] + pre + gen - hits[:, 1]).min())
                            end = cand if end is None else min(end, cand)
                        gen += need
                    real = pre + gen - (k - 1)          # frames whose 10 codes are all known
                    final = closing = False
                    if end is not None:
                        if real < end and gen < budget + (k - 1):
                            closing = True              # the end is known, its last frames are not complete yet
                        else:
                            real, final = min(real, end), True
                    elif gen >= budget + (k - 1):
                        if guarded and attempt + 1 < self.guard_tries:
                            redo = True
                            break
                        final = True
                        log.warning("no end-of-audio after %d frames for %r", gen, text[:60])
                    if cancel is not None and cancel.is_set():
                        return
                    if guarded and end is None and not final:
                        target = real + step
                        continue
                    stop = real * hop if final else real * hop - TAIL_HOLD
                    # While closing, only a unit that has played nothing yet sends a slice
                    # (a guarded one, just cleared to play); otherwise wait for the end.
                    if stop > emitted and real > 0 and (first or not closing):
                        lo = max(0, emitted // hop - self.context_frames)
                        piece = self._decode(delayed, lo, real, emitted, stop)
                        emitted = stop
                        if first and stats is not None:
                            stats["first_audio_s"] = time.perf_counter() - t0
                            stats["first_steps"] = gen
                        first = False
                        was_heard, heard = heard, heard or float(np.abs(piece).max()) > 0.01
                        yield piece
                        if final:
                            break
                        if closing:
                            target = end
                            continue
                        # Still in the opening silence: look again soon. From the first
                        # sound on, slices grow 4, 8, 16, ... frames.
                        step = 2 if not heard else 4 if not was_heard else min(step * 2, max_slice)
                        target = real + step
                        continue
                    if final:
                        break
                    if closing:
                        target = end
                        continue
                    target = real + step
                if not redo:
                    break
                attempt += 1
                log.info("%r did not end within %.1f s; generating it again", text[:40], budget / self.frame_rate)
                self._prime(state, conds)
            if stats is not None:
                stats.update(frames=gen, prompt_tokens=len(ids) + 6 + pre, attempts=attempt + 1,
                             guarded=guarded, audio_s=(emitted - pre * hop) / self.sample_rate,
                             total_s=time.perf_counter() - t0, ended=end is not None)

    # ------------------------------------------------------------------- misc

    def warmup(self, state: Any) -> None:
        # Two passes: the first also settles cuDNN's choices for the decoder's slice sizes.
        # The short line takes the other path through `synthesize` (generate, then play).
        for _ in range(2):
            for text in ("Well met, traveller. The road ahead is long, so let us be on our way.", "Well met."):
                for _ in self.synthesize(text, state):
                    pass

    def info(self) -> dict:
        info = {
            "name": self.name, "sample_rate": self.sample_rate, "streaming": True,
            "device": str(self.device), "cuda_graphs": self.lm.graph_gen is not None,
            "compiled": self.lm.optimized, "compiling": self.optimizing,
            "compile_seconds": None if self.optimize_seconds is None else round(self.optimize_seconds, 1),
            "compile_error": self.optimize_error,
            "load_seconds": round(self.load_seconds, 1), "first_frames": self.first_frames,
        }
        if self.device.type == "cuda":
            info["gpu"] = torch.cuda.get_device_name(0)
            info["vram_mb"] = round(torch.cuda.memory_reserved() / 2**20)
        return info
