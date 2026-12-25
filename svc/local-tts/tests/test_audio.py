import unittest

import numpy as np

from megaphone_tts import audio

SR = 44100


def tone(seconds: float, level: float = 0.3) -> np.ndarray:
    t = np.arange(int(seconds * SR), dtype=np.float32) / SR
    return (level * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def silence(seconds: float) -> np.ndarray:
    return np.zeros(int(seconds * SR), dtype=np.float32)


def voiced(seconds: float, f0: float = 200.0) -> np.ndarray:
    """A few harmonics, the lowest the strongest, like a sung vowel."""
    t = np.arange(int(seconds * SR), dtype=np.float64) / SR
    return sum((0.3 / k) * np.sin(2 * np.pi * f0 * k * t) for k in (1, 2, 3, 4)).astype(np.float32)


def strongest(pcm: np.ndarray) -> float:
    """Frequency of the strongest component, in Hz."""
    spectrum = np.abs(np.fft.rfft(pcm * np.hanning(len(pcm))))
    return float(spectrum.argmax()) * SR / len(pcm)


def levels(pcm: np.ndarray, frame: int = 441) -> np.ndarray:
    n = len(pcm) // frame
    return np.sqrt((pcm[: n * frame].reshape(n, frame).astype(np.float64) ** 2).mean(axis=1))


class Audible(unittest.TestCase):
    def test_silence_has_no_audible_range(self):
        self.assertIsNone(audio.audible(silence(0.5), SR))
        self.assertIsNone(audio.audible(np.zeros(3, dtype=np.float32), SR))

    def test_finds_speech_between_silences(self):
        pcm = np.concatenate([silence(0.30), tone(0.50), silence(0.20)])
        start, end = audio.audible(pcm, SR)
        self.assertAlmostEqual(start / SR, 0.30, delta=0.01)
        self.assertAlmostEqual(end / SR, 0.80, delta=0.01)

    def test_trim_removes_leading_silence_but_keeps_the_sound(self):
        pcm = np.concatenate([silence(0.30), tone(0.50), silence(0.40)])
        out = audio.trim(pcm, SR)
        self.assertLess(len(out) / SR, 0.60)
        self.assertGreater(len(out) / SR, 0.50)


def sine(freq: float, seconds: float, level: float = 1.0, sr: int = SR) -> np.ndarray:
    t = np.arange(int(seconds * sr), dtype=np.float64) / sr
    return (level * np.sin(2 * np.pi * freq * t)).astype(np.float32)


class CutAtPause(unittest.TestCase):
    """A long recording is shortened where the speaker pauses."""

    SR = 16000

    def speech(self, *parts: tuple[str, float]) -> np.ndarray:
        rng = np.random.default_rng(3)
        out = [rng.standard_normal(int(sec * self.SR)).astype(np.float32) * (0.3 if kind == "talk" else 0.0005)
               for kind, sec in parts]
        return np.concatenate(out)

    def test_a_short_recording_is_left_alone(self):
        pcm = self.speech(("talk", 2.0))
        self.assertIs(audio.cut_at_pause(pcm, self.SR, 5.0), pcm)

    def test_the_cut_falls_in_the_last_pause_before_the_limit(self):
        pcm = self.speech(("talk", 3.0), ("pause", 0.4), ("talk", 3.0), ("pause", 0.4), ("talk", 5.0))
        out = audio.cut_at_pause(pcm, self.SR, 8.0)
        self.assertAlmostEqual(len(out) / self.SR, 6.6, delta=0.15)      # middle of the second pause
        self.assertLess(np.abs(out[-int(0.05 * self.SR):]).max(), 0.01)  # ends in silence

    def test_a_brief_gap_inside_a_word_is_not_taken_for_a_pause(self):
        pcm = self.speech(("talk", 5.0), ("pause", 0.4), ("talk", 1.5), ("pause", 0.04), ("talk", 4.0))
        out = audio.cut_at_pause(pcm, self.SR, 8.0)
        self.assertAlmostEqual(len(out) / self.SR, 5.2, delta=0.15)

    def test_without_any_pause_the_quietest_moment_is_used(self):
        pcm = self.speech(("talk", 12.0))
        pcm[int(6.0 * self.SR):int(6.1 * self.SR)] *= 0.2
        out = audio.cut_at_pause(pcm, self.SR, 8.0)
        self.assertAlmostEqual(len(out) / self.SR, 6.05, delta=0.1)
        self.assertLessEqual(len(out), 8 * self.SR)


class Loudness(unittest.TestCase):
    def test_matches_the_standard_reference_tone(self):
        # ITU-R BS.1770: a full-scale 997 Hz sine in one channel reads -3.01 LKFS
        for sr in (24000, 44100, 48000):
            self.assertAlmostEqual(audio.loudness(sine(997, 3, sr=sr), sr), -3.01, delta=0.05)
        self.assertAlmostEqual(audio.loudness(sine(997, 3, 0.1), SR), -23.01, delta=0.05)

    def test_follows_the_ear_rather_than_the_meter(self):
        low, high = audio.loudness(sine(100, 3), SR), audio.loudness(sine(3000, 3), SR)
        self.assertLess(low, -4.5)             # rumble counts for less
        self.assertGreater(high, -0.5)         # presence for more

    def test_pauses_do_not_make_speech_quieter(self):
        talk = sine(997, 2, 0.1)
        with_pauses = np.concatenate([talk, silence(2), talk, silence(1)])
        # (blocks that straddle the edge of a pause still count, as the standard has it)
        self.assertAlmostEqual(audio.loudness(with_pauses, SR), audio.loudness(talk, SR), delta=0.6)

    def test_silence_and_snippets_have_no_loudness(self):
        self.assertIsNone(audio.loudness(silence(2), SR))
        self.assertIsNone(audio.loudness(sine(997, 0.05), SR))

    def test_measuring_in_pieces_gives_the_same_answer(self):
        pcm = np.concatenate([sine(300, 1.3, 0.2), silence(0.4), sine(1200, 2.1, 0.05)])
        meter = audio.LoudnessMeter(SR)
        for i in range(0, len(pcm), 3001):
            meter.add(pcm[i : i + 3001])
        self.assertAlmostEqual(meter.value(), audio.loudness(pcm, SR), delta=0.01)
        self.assertAlmostEqual(meter.seconds, len(pcm) / SR, delta=0.1)


class Levelling(unittest.TestCase):
    def take(self, level: float, seconds: float = 6.0) -> list[np.ndarray]:
        pcm = sine(997, seconds, level)
        step = SR // 4
        return [pcm[i : i + step] for i in range(0, len(pcm), step)]

    def test_a_take_at_the_expected_level_is_left_alone(self):
        raw = audio.loudness(sine(997, 3, 0.1), SR)
        lev = audio.Leveller(SR, target=-21.0, gain_db=-21.0 - raw)
        out = np.concatenate([lev.apply(p) for p in self.take(0.1)])
        self.assertAlmostEqual(audio.loudness(out, SR), -21.0, delta=0.1)
        self.assertAlmostEqual(lev.gain_db, lev.start_db, delta=0.05)

    def test_a_take_that_came_out_louder_is_brought_down_gradually(self):
        raw = audio.loudness(sine(997, 3, 0.1), SR)
        lev = audio.Leveller(SR, target=-21.0, gain_db=-21.0 - raw)         # expects 0.1 ...
        pieces = [lev.apply(p) for p in self.take(0.1 * 10 ** (4 / 20))]    # ... gets 4 dB more
        self.assertAlmostEqual(audio.loudness(pieces[0], SR), -17.0, delta=0.2)   # nothing known yet
        self.assertAlmostEqual(audio.loudness(np.concatenate(pieces[-8:]), SR), -21.0, delta=0.3)
        # never faster than the slew limit: no audible step anywhere
        out = np.concatenate(pieces)
        env = np.array([np.abs(out[i : i + SR // 10]).max() for i in range(0, len(out) - SR // 10, SR // 10)])
        steps = np.abs(np.diff(20 * np.log10(env)))
        self.assertLess(steps.max(), audio.Leveller.SLEW / 10 + 0.05)

    def test_the_gain_never_strays_far_from_its_start(self):
        lev = audio.Leveller(SR, target=-21.0, gain_db=0.0)
        for p in self.take(0.9, seconds=12):
            lev.apply(p)
        self.assertGreaterEqual(lev.gain_db, -audio.Leveller.REACH - 0.01)


class Peaks(unittest.TestCase):
    def test_quiet_audio_is_untouched(self):
        pcm = tone(0.2, 0.5)
        np.testing.assert_array_equal(audio.soften(pcm), pcm)

    def test_peaks_are_rounded_off_below_full_scale(self):
        pcm = tone(0.2, 1.6)
        out = audio.soften(pcm)
        self.assertLess(float(np.abs(out).max()), 0.99)
        self.assertGreater(float(np.abs(out).max()), 0.9)
        quiet = np.abs(pcm) <= 0.8
        np.testing.assert_array_equal(out[quiet], pcm[quiet])


class Encoders(unittest.TestCase):
    def test_pcm_is_passed_through_as_little_endian_16_bit(self):
        enc = audio.make_encoder("pcm", SR)
        data = enc.header() + enc.feed(np.array([0, 1, -1, 32767, -32768], dtype=np.int16)) + enc.finish()
        self.assertEqual(data, b"\x00\x00\x01\x00\xff\xff\xff\x7f\x00\x80")

    def test_wav_starts_with_a_riff_header(self):
        enc = audio.make_encoder("wav", SR)
        self.assertEqual(enc.header()[:4], b"RIFF")

    def test_mp3_produces_frames(self):
        enc = audio.make_encoder("mp3", SR)
        data = enc.header() + enc.feed(audio.to_int16(tone(0.5))) + enc.finish()
        self.assertGreater(len(data), 1000)

    def test_to_int16_clips_instead_of_wrapping(self):
        out = audio.to_int16(np.array([2.0, -2.0, 0.0], dtype=np.float32))
        self.assertEqual(out.dtype, np.int16)
        self.assertGreater(out[0], 30000)
        self.assertLess(out[1], -30000)


class Stretch(unittest.TestCase):
    def test_longer_at_the_same_pitch_and_level(self):
        src = voiced(1.0)
        out = audio.stretch(src, SR, 1.2)
        self.assertEqual(len(out), round(len(src) * 1.2))
        inner = out[SR // 10:-SR // 10]
        self.assertAlmostEqual(strongest(inner), 200.0, delta=2.0)
        was = levels(src).mean()
        self.assertLess(np.abs(levels(inner) - was).max(), 0.05 * was)      # no holes or bumps where frames meet

    def test_shorter_at_the_same_pitch(self):
        src = voiced(1.0)
        out = audio.stretch(src, SR, 0.8)
        self.assertEqual(len(out), round(len(src) * 0.8))
        self.assertAlmostEqual(strongest(out[SR // 10:-SR // 10]), 200.0, delta=2.0)

    def test_a_factor_of_one_changes_nothing(self):
        src = voiced(0.5)
        np.testing.assert_array_equal(audio.stretch(src, SR, 1.0), src)

    def test_a_pause_stays_a_pause(self):
        src = np.concatenate([voiced(0.4), silence(0.4), voiced(0.4)])
        out = audio.stretch(src, SR, 1.25)
        level = levels(out)                                  # 10 ms steps
        self.assertLess(level[56:94].max(), 0.001)           # 0.5 s to 1.0 s after stretching, less the edges
        self.assertGreater(level[10:40].min(), 0.1)
        self.assertGreater(level[110:140].min(), 0.1)


class RaiseVoice(unittest.TestCase):
    def test_the_pitch_goes_up_and_the_length_stays(self):
        src = voiced(1.0, 200.0)
        out = audio.raise_voice(src, SR, 1.2)
        self.assertEqual(len(out), len(src))
        self.assertAlmostEqual(strongest(out[SR // 10:-SR // 10]), 240.0, delta=2.0)

    def test_everything_in_the_sound_moves_by_the_same_ratio(self):
        out = audio.raise_voice(voiced(1.0, 200.0), SR, 1.2)[SR // 10:-SR // 10]
        spectrum = np.abs(np.fft.rfft(out * np.hanning(len(out))))
        at = lambda hz: spectrum[int(round(hz * len(out) / SR)) - 3:int(round(hz * len(out) / SR)) + 4].max()  # noqa: E731
        for harmonic in (2, 3, 4):
            self.assertGreater(at(240.0 * harmonic), 20 * at(200.0 * harmonic))
            self.assertAlmostEqual(at(240.0 * harmonic) / at(240.0), 1 / harmonic, delta=0.05)

    def test_it_can_lower_a_voice_too(self):
        out = audio.raise_voice(voiced(1.0, 200.0), SR, 0.8)
        self.assertEqual(len(out), SR)
        self.assertAlmostEqual(strongest(out[SR // 10:-SR // 10]), 160.0, delta=2.0)

    def test_pauses_stay_where_they_were(self):
        src = np.concatenate([voiced(0.4), silence(0.4), voiced(0.4)])
        level = levels(audio.raise_voice(src, SR, 1.15))
        self.assertLess(level[45:75].max(), 0.001)
        self.assertGreater(level[10:35].min(), 0.1)
        self.assertGreater(level[85:110].min(), 0.1)


if __name__ == "__main__":
    unittest.main()
