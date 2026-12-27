"""When a line may end: the model sometimes takes a pause inside a line for its end."""

import threading
import unittest

import numpy as np
import torch

from megaphone_tts.engines.zonos3 import Zonos3Engine

LINE = "And...I am decided, kupo! Gather your friends before me now, so that I need not repeat myself...needlessly."
EOS = 1024
BOOKS = 10


class ScriptedModel:
    """Stands in for the language model: wants to end at the given frames, if it may."""
    eos_id = EOS
    max_frames = 900

    def __init__(self, ends):
        self.ends, self.allowed, self.frames = set(ends), True, []

    def room(self):
        return 900

    def embed_text(self, ids):
        return torch.zeros(len(ids), 4)

    def feed(self, embeds):
        pass

    def start(self, last_frame, seed=None):
        self.frames = []

    def allow_end(self, allowed):
        self.allowed = allowed

    def generate(self, steps):
        for _ in range(steps):
            row = np.zeros(BOOKS, dtype=np.int64)
            if len(self.frames) in self.ends and self.allowed:
                row[0] = EOS
            self.frames.append(row)

    def read(self, start, stop):
        return torch.from_numpy(np.stack(self.frames[start:stop]))


def engine(ends):
    e = Zonos3Engine.__new__(Zonos3Engine)
    e.lm = ScriptedModel(ends)
    e.codebooks, e.hop, e.prefill_frames, e.frame_rate, e.sample_rate = BOOKS, 2940, 3, 15.0, 44100
    e.guard_bytes, e.guard_tries, e.seed = 12, 3, None
    e.first_frames, e.max_slice, e.context_frames, e.eos_token = 6, 32, 150, 1
    e.prefill, e.prefill_embeds = torch.zeros(3, BOOKS, dtype=torch.long), torch.zeros(2, 4)
    e._urgent, e._lock = threading.Event(), threading.Lock()
    e._text_ids = lambda text, language: list(range(len(text) // 4 + 1))
    e._condition_ids = lambda speed, nbytes=80: ()
    e._prime = lambda state, conds: None
    e._decode = lambda delayed, lo, hi, start, stop: np.full(stop - start, 0.1, dtype=np.float32)
    return e


def seconds(ends, text=LINE, speed=1.0):
    stats = {}
    audio = np.concatenate(list(engine(ends).synthesize(text, None, speed=speed, stats=stats)))
    return len(audio) / 44100, stats


class EndingTests(unittest.TestCase):
    def test_pause_early_in_a_line_does_not_end_it(self):
        length, stats = seconds([7, 100])
        self.assertAlmostEqual(length, 100 / 15, delta=0.3)
        self.assertTrue(stats["ended"])

    def test_same_at_a_faster_pace(self):
        length, _ = seconds([7, 27, 90], speed=1.25)
        self.assertAlmostEqual(length, 90 / 15, delta=0.3)

    def test_ordinary_end_is_kept(self):
        for speed, end in ((1.0, 105), (1.25, 84), (2.0, 55)):     # 15 to 30 characters a second
            length, _ = seconds([end], speed=speed)
            self.assertAlmostEqual(length, end / 15, delta=0.3)

    def test_short_and_drawn_out_words_may_end_at_once(self):
        least = engine([])._least_frames
        for text in ("Hm?", "Grrr...", "...", "No."):
            self.assertLessEqual(least(text, 1.0), 4)

    def test_slow_speech_does_not_ask_for_more(self):
        least = engine([])._least_frames
        self.assertEqual(least(LINE, 0.5), least(LINE, 1.0))


if __name__ == "__main__":
    unittest.main()
