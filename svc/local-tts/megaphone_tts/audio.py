"""PCM shaping and stream encoders."""

from __future__ import annotations

import struct

import numpy as np


def to_int16(pcm: np.ndarray) -> np.ndarray:
    return (np.clip(pcm, -1.0, 1.0) * 32767.0).astype(np.int16)


def _edges(pcm: np.ndarray, sr: int, threshold_db: float = -42.0) -> tuple[int, int]:
    """First and last sample index of audible content, using 5 ms RMS frames."""
    frame = max(1, sr // 200)
    n = len(pcm) // frame
    if n == 0:
        return 0, len(pcm)
    rms = np.sqrt((pcm[: n * frame].reshape(n, frame).astype(np.float32) ** 2).mean(axis=1) + 1e-12)
    loud = np.nonzero(rms > 10 ** (threshold_db / 20))[0]
    if len(loud) == 0:
        return 0, len(pcm)
    return int(loud[0]) * frame, min(len(pcm), (int(loud[-1]) + 1) * frame)


def audible(pcm: np.ndarray, sr: int, threshold_db: float = -42.0) -> tuple[int, int] | None:
    """Sample range of the audible content, or None when there is none (5 ms RMS frames)."""
    frame = max(1, sr // 200)
    n = len(pcm) // frame
    if n == 0:
        return None
    rms = np.sqrt((pcm[: n * frame].reshape(n, frame).astype(np.float32) ** 2).mean(axis=1) + 1e-12)
    loud = np.nonzero(rms > 10 ** (threshold_db / 20))[0]
    if len(loud) == 0:
        return None
    return int(loud[0]) * frame, min(len(pcm), (int(loud[-1]) + 1) * frame)


def trim(pcm: np.ndarray, sr: int, *, lead: bool = True, tail: bool = True,
         keep_lead: float = 0.008, keep_tail: float = 0.04) -> np.ndarray:
    """Cut silence off the ends. Leading silence is pure added latency."""
    start, end = _edges(pcm, sr)
    a = max(0, start - int(keep_lead * sr)) if lead else 0
    b = min(len(pcm), end + int(keep_tail * sr)) if tail else len(pcm)
    return pcm[a:b] if b > a else pcm


def cut_at_pause(pcm: np.ndarray, sr: int, max_seconds: float, *, look_back: float = 0.45,
                 min_pause: float = 0.15) -> np.ndarray:
    """Shortens a recording to ``max_seconds`` at most, cutting in a pause, not in a word.

    The last pause in the final ``look_back`` share of the allowed length is used;
    if the speaker never pauses there, the quietest moment is.
    """
    limit = int(max_seconds * sr)
    if len(pcm) <= limit:
        return pcm
    hop = max(1, int(0.01 * sr))
    first = int(limit * (1.0 - look_back)) // hop
    count = limit // hop - first
    if count < 2:
        return pcm[:limit]
    frames = pcm[first * hop:(first + count) * hop].reshape(count, hop).astype(np.float64)
    level = np.sqrt((frames * frames).mean(axis=1))
    loud = float(np.sqrt(np.mean(np.square(pcm[:limit], dtype=np.float64)))) or 1.0
    quiet = level < loud * 10 ** (-30 / 20)
    need = max(1, int(min_pause * sr / hop))
    cut = None
    run_end = None
    for i in range(count - 1, -1, -1):          # latest pause first
        if quiet[i]:
            run_end = i if run_end is None else run_end
            if run_end - i + 1 >= need and (i == 0 or not quiet[i - 1]):
                cut = (i + run_end + 1) // 2
                break
        else:
            run_end = None
    if cut is None:
        width = min(count, 5)
        smooth = np.convolve(level, np.ones(width) / width, mode="valid")
        cut = int(smooth.argmin()) + width // 2
    return fade(pcm[:(first + cut) * hop], sr, fade_in=0.0)


def stretch(pcm: np.ndarray, sr: int, factor: float, *, frame: float = 0.03, search: float = 0.01) -> np.ndarray:
    """Makes speech ``factor`` times as long without changing its pitch.

    Overlapping frames are laid down further apart (or closer) than they were taken.
    Each one is taken, within ``search`` seconds of its place, where it best continues
    the frame before it, so that no period of the voice is cut in two (WSOLA).
    """
    x = np.asarray(pcm, dtype=np.float32)
    hop = max(8, int(frame * sr) // 2)
    size = 2 * hop
    if abs(factor - 1.0) < 1e-3 or len(x) < 2 * size:
        return x.copy()
    reach = max(1, int(search * sr))
    window = np.hanning(size + 1)[:-1].astype(np.float32)     # at half overlap these add up to exactly 1
    total = int(round(len(x) * factor))
    count = total // hop + 3
    # One hop of silence in front, so that the first frame's fade-in falls on nothing.
    padded = np.concatenate([np.zeros(reach + hop, np.float32), x,
                             np.zeros(4 * size + 2 * reach, np.float32)])
    out = np.zeros(count * hop + size, np.float32)
    at = reach
    out[:size] += window * padded[at:at + size]
    for k in range(1, count):
        nominal = reach + int(round(k * hop / factor))
        if nominal + reach + size > len(padded) or at + hop + size > len(padded):
            break
        follows = padded[at + hop:at + hop + size]           # what came next in the recording
        region = padded[nominal - reach:nominal + reach + size]
        at = nominal
        if float(follows @ follows) > 1e-8:
            match = np.correlate(region, follows, mode="valid")
            power = np.cumsum(np.concatenate([[0.0], region.astype(np.float64) ** 2]))
            match = match / np.sqrt(power[size:] - power[:-size] + 1e-9)
            at = nominal - reach + int(match.argmax())
        out[k * hop:k * hop + size] += window * padded[at:at + size]
    return out[hop:hop + total]


def raise_voice(pcm: np.ndarray, sr: int, ratio: float) -> np.ndarray:
    """Pitch and resonances up by ``ratio`` (down if below 1); pace and length stay.

    This is how a smaller speaker sounds: the recording is played faster, which
    raises everything in it alike, and is then stretched back to its length.
    """
    x = np.asarray(pcm, dtype=np.float32)
    n = len(x)
    m = int(round(n / ratio))
    if abs(ratio - 1.0) < 1e-3 or n < 16 or m < 16:
        return x.copy()
    spectrum = np.fft.rfft(x.astype(np.float64))
    keep = m // 2 + 1
    if keep <= len(spectrum):
        spectrum = spectrum[:keep].copy()                    # what would end up above half the sample rate goes
        edge = max(1, keep // 50)
        spectrum[-edge:] *= np.cos(np.linspace(0.0, np.pi / 2, edge)) ** 2
    else:
        spectrum = np.concatenate([spectrum, np.zeros(keep - len(spectrum), dtype=spectrum.dtype)])
    fast = (np.fft.irfft(spectrum, m) * (m / n)).astype(np.float32)
    out = stretch(fast, sr, n / m)
    if len(out) < n:
        out = np.concatenate([out, np.zeros(n - len(out), np.float32)])
    return out[:n]


def fade(pcm: np.ndarray, sr: int, *, fade_in: float = 0.003, fade_out: float = 0.006) -> np.ndarray:
    pcm = pcm.copy()
    n_in, n_out = min(len(pcm), int(fade_in * sr)), min(len(pcm), int(fade_out * sr))
    if n_in > 1:
        pcm[:n_in] *= np.linspace(0.0, 1.0, n_in, dtype=np.float32)
    if n_out > 1:
        pcm[-n_out:] *= np.linspace(1.0, 0.0, n_out, dtype=np.float32)
    return pcm


# ITU-R BS.1770 "K" weighting, as its two 48 kHz filters. Their response is taken at
# the true frequency of each FFT bin, so the measure is right at any sample rate.
_K_STAGES = (
    ((1.53512485958697, -2.69169618940638, 1.19839281085285), (1.0, -1.69065929318241, 0.73248077421585)),
    ((1.0, -2.0, 1.0), (1.0, -1.99004745483398, 0.99007225036621)),
)


class LoudnessMeter:
    """How loud speech sounds, in LUFS (ITU-R BS.1770 with gating), for audio that arrives in pieces.

    Unlike a plain RMS level this follows the ear: it counts the frequencies we
    hear best more than the rumble below them, and leaves out pauses and
    trailing-off syllables, so a deep voice and a bright one that measure the
    same also sound equally loud.

    The audio is weighted in 100 ms segments, in the frequency domain; the
    standard's 400 ms blocks are four of those. Adding audio costs microseconds.
    """

    def __init__(self, sr: int):
        self.sr = sr
        self.hop = int(0.1 * sr)
        z = np.exp(-2j * np.pi * np.minimum(np.fft.rfftfreq(self.hop, 1.0 / sr), 23_900.0) / 48_000.0)
        h = np.ones(len(z), dtype=np.complex128)
        for num, den in _K_STAGES:
            h *= (num[0] + num[1] * z + num[2] * z * z) / (den[0] + den[1] * z + den[2] * z * z)
        w = 2.0 * np.abs(h) ** 2 / float(self.hop) ** 2      # one-sided spectrum -> mean square
        w[0] /= 2.0
        if self.hop % 2 == 0:
            w[-1] /= 2.0
        self._w = w.astype(np.float32)
        self._rest = np.zeros(0, dtype=np.float32)
        self._power: list[np.ndarray] = []                   # weighted mean square per segment

    def add(self, pcm: np.ndarray) -> None:
        x = np.asarray(pcm, dtype=np.float32).reshape(-1)
        if len(self._rest):
            x = np.concatenate([self._rest, x])
        m = len(x) // self.hop
        self._rest = x[m * self.hop :]
        if m:
            spec = np.fft.rfft(x[: m * self.hop].reshape(m, self.hop), axis=1)
            self._power.append((spec.real ** 2 + spec.imag ** 2) @ self._w)

    @property
    def seconds(self) -> float:
        """Audio measured so far."""
        return 0.1 * sum(len(p) for p in self._power)

    def value(self) -> float | None:
        """Loudness of everything added so far; None while there is too little sound to tell."""
        if not self._power:
            return None
        seg = np.concatenate(self._power).astype(np.float64)
        if len(seg) < 2:
            return None
        if len(seg) >= 4:
            c = np.concatenate([[0.0], np.cumsum(seg)])
            seg = (c[4:] - c[:-4]) / 4.0                      # 400 ms blocks, 100 ms apart
        seg = seg[seg > 10 ** ((-70.0 + 0.691) / 10)]         # absolute gate
        if not len(seg):
            return None
        seg = seg[seg >= seg.mean() * 10 ** (-10.0 / 10)]     # relative gate: 10 LU below the rest
        return float(-0.691 + 10 * np.log10(seg.mean()))


def loudness(pcm: np.ndarray, sr: int) -> float | None:
    """Loudness of ``pcm`` in LUFS, or None if it is too short or silent to tell."""
    meter = LoudnessMeter(sr)
    meter.add(pcm)
    return meter.value()


class Leveller:
    """Brings one take to the target loudness while it is being sent.

    The gain starts at what the voice is known to need. A take still comes out a
    decibel or two louder or quieter than the voice's usual, so once enough of it
    has been heard its own loudness takes over, and the gain glides there too
    slowly to be noticed as a change.
    """

    FROM = 0.6       # seconds of the take that must exist before its loudness counts at all
    FULL = 2.4       # ... and from where on it counts fully
    SLEW = 2.5       # dB per second of audio the gain may move
    REACH = 6.0      # dB the gain may end up away from where it started

    def __init__(self, sr: int, target: float, gain_db: float):
        self.sr = sr
        self.target = target
        self.start_db = self.gain_db = float(gain_db)
        self.meter = LoudnessMeter(sr)

    def apply(self, pcm: np.ndarray) -> np.ndarray:
        """Returns the next piece of the take at the right level."""
        if not len(pcm):
            return pcm
        self.meter.add(pcm)
        want = self.gain_db
        heard, seconds = self.meter.value(), self.meter.seconds
        if heard is not None and seconds > self.FROM:
            trust = min(1.0, (seconds - self.FROM) / (self.FULL - self.FROM))
            want = self.start_db + trust * (self.target - heard - self.start_db)
            want = min(self.start_db + self.REACH, max(self.start_db - self.REACH, want))
        most = self.SLEW * len(pcm) / self.sr
        end_db = self.gain_db + min(most, max(-most, want - self.gain_db))
        if abs(end_db - self.gain_db) < 0.01:
            out = pcm * np.float32(10 ** (self.gain_db / 20))
        else:
            out = pcm * 10 ** (np.linspace(self.gain_db, end_db, len(pcm), dtype=np.float32) / 20)
            self.gain_db = end_db
        return out.astype(np.float32, copy=False)


def soften(pcm: np.ndarray, knee: float = 0.8, ceiling: float = 0.99) -> np.ndarray:
    """Rounds off peaks above ``knee`` so that they approach ``ceiling`` instead of clipping."""
    if not len(pcm):
        return pcm
    mag = np.abs(pcm)
    over = mag > knee
    if not over.any():
        return pcm
    out = pcm.copy()
    span = ceiling - knee
    out[over] = np.sign(pcm[over]) * (knee + span * np.tanh((mag[over] - knee) / span))
    return out


def pause_after(unit: str, *, last: bool) -> float:
    """Seconds of silence to leave after a synthesis unit."""
    if last:
        return 0.06
    u = unit.rstrip("\"') ")
    if u.endswith("..."):
        return 0.30
    if u.endswith((".", "!", "?")):
        return 0.20
    if u.endswith((",", ";", ":")):
        return 0.08
    return 0.12


# ---------------------------------------------------------------- encoders
class PcmEncoder:
    """Raw signed 16-bit little-endian mono: zero encode latency."""
    media_type = "audio/L16"

    def __init__(self, sample_rate: int):
        self.sample_rate = sample_rate

    def header(self) -> bytes:
        return b""

    def feed(self, pcm16: np.ndarray) -> bytes:
        return pcm16.astype("<i2", copy=False).tobytes()

    def finish(self) -> bytes:
        return b""


class WavEncoder(PcmEncoder):
    """Streaming WAV (unknown length). Handy for curl and browsers."""
    media_type = "audio/wav"

    def header(self) -> bytes:
        sr = self.sample_rate
        return (b"RIFF" + struct.pack("<I", 0xFFFFFFFF) + b"WAVEfmt " +
                struct.pack("<IHHIIHH", 16, 1, 1, sr, sr * 2, 2, 16) +
                b"data" + struct.pack("<I", 0xFFFFFFFF))


_MP3_RATES = (48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000)


class Mp3Encoder:
    """Incremental MP3, the format the stock xiv-megaphone player expects."""
    media_type = "audio/mpeg"

    def __init__(self, sample_rate: int, bitrate: int = 128):
        import lameenc
        if sample_rate not in _MP3_RATES:
            raise ValueError(f"MP3 cannot carry {sample_rate} Hz audio")
        self.sample_rate = sample_rate
        enc = lameenc.Encoder()
        # MPEG-2 (<=24 kHz) tops out at 160 kbps.
        enc.set_bit_rate(min(bitrate, 160) if sample_rate <= 24000 else bitrate)
        enc.set_in_sample_rate(sample_rate)
        enc.set_channels(1)
        enc.set_quality(7)      # fast; inaudible difference for speech at this bitrate
        enc.silence()
        self._enc = enc

    def header(self) -> bytes:
        return b""

    def feed(self, pcm16: np.ndarray) -> bytes:
        return bytes(self._enc.encode(pcm16.astype("<i2", copy=False).tobytes()))

    def finish(self) -> bytes:
        return bytes(self._enc.flush())


def make_encoder(fmt: str, sample_rate: int, bitrate: int = 128):
    fmt = (fmt or "mp3").lower()
    if fmt in ("mp3", "mpeg"):
        return Mp3Encoder(sample_rate, bitrate)
    if fmt == "wav":
        return WavEncoder(sample_rate)
    if fmt in ("pcm", "raw", "l16", "s16le"):
        return PcmEncoder(sample_rate)
    raise ValueError(f"unknown audio format {fmt!r}")
