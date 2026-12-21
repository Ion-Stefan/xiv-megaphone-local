import asyncio
import tempfile
import unittest
from pathlib import Path

import numpy as np

from megaphone_tts import audio
from megaphone_tts.engines.tone import ToneEngine
from megaphone_tts.streams import Synthesizer
from megaphone_tts.voices import Voice


def voice(name: str = "hyur_m_1") -> Voice:
    return Voice(name, Path(f"/nonexistent/{name}.mp3"), "transcript", "hyur_m", "pool")


async def say(synth: Synthesizer, units: list[str], v: Voice, cancel: bool = False):
    """Submits a line the way the server does (inside the event loop) and reads all of it."""
    line = synth.submit(units, v)
    if cancel:
        assert synth.cancel(line.id)
    blocks = [b async for b in line.read()]
    return line, (np.concatenate(blocks) if blocks else np.zeros(0, dtype=np.int16))


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, 20))


class Lines(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.synth = Synthesizer(ToneEngine(), cache_dir=Path(self.tmp.name))

    def tearDown(self):
        self.synth.shutdown()
        self.tmp.cleanup()

    def test_a_line_is_synthesised_and_streamed(self):
        line, pcm = run(say(self.synth, ["Well met, adventurer.", "The road is long."], voice()))
        self.assertIsNone(line.error)
        self.assertEqual(pcm.dtype, np.int16)
        self.assertGreater(len(pcm) / self.synth.sr, 1.0)
        self.assertGreater(int(np.abs(pcm).max()), 1000)
        self.assertIsNotNone(line.t_first_audio)

    def test_a_repeated_line_comes_from_the_cache(self):
        units = ["Pray return to the Waking Sands."]
        first, a = run(say(self.synth, units, voice()))
        again, b = run(say(self.synth, units, voice()))
        self.assertFalse(first.cached)
        self.assertTrue(again.cached)
        np.testing.assert_array_equal(a, b)

    def test_voice_speed_and_language_are_part_of_the_cache_key(self):
        key = self.synth.key_for("Hello there.", voice("hyur_m_1"), 1.0, "en")
        self.assertNotEqual(key, self.synth.key_for("Hello there.", voice("hyur_m_2"), 1.0, "en"))
        self.assertNotEqual(key, self.synth.key_for("Hello there.", voice("hyur_m_1"), 1.25, "en"))
        self.assertNotEqual(key, self.synth.key_for("Hello there.", voice("hyur_m_1"), 1.0, "ja"))

    def test_a_cancelled_line_stops(self):
        slow = Synthesizer(ToneEngine(delay=0.3), cache_dir=None)
        try:
            line, _ = run(say(slow, ["One.", "Two.", "Three.", "Four.", "Five."], voice(), cancel=True))
            self.assertLess(line.next_unit, 5)
        finally:
            slow.shutdown()


def lufs(pcm: np.ndarray, sr: int) -> float:
    return audio.loudness(pcm.astype(np.float32) / 32768.0, sr)


class Loudness(unittest.TestCase):
    """Every voice is heard at the same level, however loud the model speaks in it."""

    LEVELS = {"quiet_1": 0.03, "middle_1": 0.1, "loud_1": 0.4}      # 22 dB apart at the source
    LONG = ["Pray return to the Waking Sands at once, for the Antecedent would have words with you."]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.synth = Synthesizer(ToneEngine(levels=self.LEVELS), cache_dir=Path(self.tmp.name), target_lufs=-21.0)

    def tearDown(self):
        self.synth.shutdown()
        self.tmp.cleanup()

    def test_voices_of_different_loudness_come_out_alike(self):
        out = {}
        for name in self.LEVELS:
            line, pcm = run(say(self.synth, self.LONG, voice(name)))
            out[name] = lufs(pcm, self.synth.sr)
            self.assertAlmostEqual(line.lufs, out[name], delta=0.1)
        for name, level in out.items():
            self.assertAlmostEqual(level, -21.0, delta=1.0, msg=name)

    def test_a_measured_voice_is_right_from_its_first_sound(self):
        for name in self.LEVELS:
            self.assertTrue(self.synth.calibrate(voice(name), background=False))
        for name in self.LEVELS:
            _, pcm = run(say(self.synth, ["A short one."], voice(name)))       # too short to level by itself
            self.assertAlmostEqual(lufs(pcm, self.synth.sr), -21.0, delta=1.0, msg=name)

    def test_an_unmeasured_voice_starts_from_the_usual_of_the_others(self):
        self.synth.calibrate(voice("middle_1"), background=False)
        self.assertAlmostEqual(self.synth.voice_level(voice("never_heard_1")),
                               self.synth.voice_level(voice("middle_1")), delta=0.01)

    def test_a_repeated_line_is_played_exactly_on_target(self):
        first, a = run(say(self.synth, self.LONG, voice("loud_1")))             # nothing known yet: levelled on the way
        again, b = run(say(self.synth, self.LONG, voice("loud_1")))
        self.assertTrue(again.cached)
        self.assertAlmostEqual(lufs(b, self.synth.sr), -21.0, delta=0.3)

    def test_a_streaming_engine_is_levelled_while_it_plays(self):
        class Streaming(ToneEngine):
            streaming = True

        synth = Synthesizer(Streaming(levels=self.LEVELS), cache_dir=None, target_lufs=-21.0)
        try:
            sr = synth.sr
            synth.calibrate(voice("middle_1"), background=False)
            # "loud_1" has never spoken: it starts from the level of the voice that has,
            # 12 dB too loud, and is brought to the target while the line plays
            long = ["This is a long line. " * 12]
            _, pcm = run(say(synth, long, voice("loud_1")))
            self.assertGreater(lufs(pcm[:sr // 2], sr), -12.0)
            self.assertAlmostEqual(lufs(pcm[-3 * sr:], sr), -15.0, delta=0.5)   # as far as one line may move
            # ... and from then on the voice is known
            _, pcm = run(say(synth, ["Another line in the same voice, of some length."], voice("loud_1")))
            self.assertAlmostEqual(lufs(pcm, sr), -21.0, delta=1.0)
            self.assertAlmostEqual(lufs(pcm[:sr // 2], sr), -21.0, delta=1.0)
        finally:
            synth.shutdown()

    def test_levels_survive_a_restart(self):
        self.synth.calibrate(voice("quiet_1"), background=False)
        learned = dict(self.synth._levels)
        self.assertTrue(learned)
        reborn = Synthesizer(ToneEngine(), cache_dir=Path(self.tmp.name))
        try:
            self.assertEqual(set(reborn._levels), set(learned))
            self.assertAlmostEqual(reborn.voice_level(voice("quiet_1")), self.synth.voice_level(voice("quiet_1")), delta=0.01)
        finally:
            reborn.shutdown()

    def test_background_measurement_gives_way_to_a_line(self):
        slow = Synthesizer(ToneEngine(delay=1.5), cache_dir=None)
        try:
            async def scene():
                measuring = asyncio.get_running_loop().run_in_executor(None, slow.calibrate, voice("elezen_f_2"))
                await asyncio.sleep(0.2)                                  # the measurement is under way
                t0 = asyncio.get_running_loop().time()
                slow.submit(["Out of my way."], voice())
                finished = await measuring
                return finished, asyncio.get_running_loop().time() - t0
            finished, waited = run(scene())
            self.assertFalse(finished)                                    # to be tried again later
            self.assertLess(waited, 0.5)                                  # not the 4.5 s the measurement takes
            self.assertFalse(slow.has_level(voice("elezen_f_2")))
        finally:
            slow.shutdown()


if __name__ == "__main__":
    unittest.main()
