import io
import json
import os
import tempfile
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

from megaphone_tts import uploads
from megaphone_tts.engines.tone import ToneEngine
from megaphone_tts.streams import Synthesizer
from megaphone_tts.voices import UPLOADS, VoiceLibrary, encoded_path

SR = 22050


def speech(seconds: float, level: float = 0.3, lead: float = 0.0, tail: float = 0.0) -> np.ndarray:
    t = np.arange(int(seconds * SR)) / SR
    body = level * np.sin(2 * np.pi * 180 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 4 * t))
    return np.concatenate([np.zeros(int(lead * SR)), body, np.zeros(int(tail * SR))]).astype(np.float32)


def as_file(pcm: np.ndarray, fmt: str = "WAV", sr: int = SR) -> bytes:
    buf = io.BytesIO()
    sf.write(buf, pcm, sr, format=fmt)
    return buf.getvalue()


class ReadingAClip(unittest.TestCase):
    def test_a_recording_is_trimmed_and_levelled(self):
        pcm, sr = uploads.read_clip(as_file(speech(8, 0.05, lead=1.0, tail=2.0)))
        self.assertEqual(sr, SR)
        self.assertAlmostEqual(len(pcm) / sr, 8.0, delta=0.2)
        self.assertAlmostEqual(float(np.abs(pcm).max()), 0.9, delta=0.01)

    def test_other_formats_and_stereo_are_accepted(self):
        stereo = np.stack([speech(6), speech(6)], axis=1)
        for fmt in ("FLAC", "OGG", "MP3"):
            pcm, _ = uploads.read_clip(as_file(stereo, fmt))
            self.assertEqual(pcm.ndim, 1)
            self.assertAlmostEqual(len(pcm) / SR, 6.0, delta=0.3)

    def test_only_the_first_half_minute_is_kept(self):
        pcm, sr = uploads.read_clip(as_file(speech(45)))
        self.assertAlmostEqual(len(pcm) / sr, uploads.MAX_SECONDS, delta=0.1)

    def test_what_cannot_be_a_voice_is_refused_with_a_reason(self):
        for data, word in ((b"this is not audio at all", "could not be read"),
                           (as_file(speech(1.0)), "seconds of sound"),
                           (as_file(speech(6, lead=0, tail=0) * 0), "silent"),
                           (as_file(speech(6), sr=8000), "sample rate")):
            with self.assertRaises(uploads.ClipError) as caught:
                uploads.read_clip(data)
            self.assertIn(word, str(caught.exception))


class Library(unittest.TestCase):
    """Uploaded clips take a voice's place in the library."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "voices"
        (self.root / "audio").mkdir(parents=True)
        roster = {"voices": [
            {"id": "hyur_m", "kind": "pool", "race": "hyur", "gender": "male", "text": "Well met."},
            {"id": "child_m", "kind": "pool", "archetype": "child", "gender": "male", "text": "Hi!", "borrow": "hyur_m"},
            {"id": "cid", "kind": "named", "speakers": ["cid"], "text": "Leave it to me."},
        ]}
        (self.root / "roster.json").write_text(json.dumps(roster))
        for n in (1, 2):
            sf.write(str(self.root / "audio" / f"hyur_m_{n}.wav"), speech(4), SR)
        standin = Path(self.tmp.name) / "Gaspard.safetensors"
        standin.write_bytes(b"")
        self.standins = {"Gaspard": {"path": standin, "gender": "male"}}

    def tearDown(self):
        self.tmp.cleanup()

    def load(self) -> VoiceLibrary:
        return VoiceLibrary.load(self.root, standins=self.standins)

    def test_an_upload_replaces_one_voice_and_leaves_the_rest(self):
        before = self.load()
        dest = uploads.store(self.root, "hyur_m_2", as_file(speech(7)))
        self.assertEqual(dest, self.root / UPLOADS / "hyur_m_2.wav")
        lib = self.load()
        self.assertEqual([v.id for v in lib.groups["hyur_m"]], ["hyur_m_1", "hyur_m_2"])
        mine = lib.voices["hyur_m_2"]
        self.assertEqual((mine.source, mine.replaces, mine.path), ("upload", "clip", dest))
        self.assertEqual(lib.voices["hyur_m_1"], before.voices["hyur_m_1"])
        # whoever borrows the voice follows it
        self.assertEqual(lib.voices["child_m_2"].path, dest)
        self.assertEqual(lib.meta["hyur_m"], {"race": "hyur", "gender": "male"})

    def test_a_stand_in_can_be_replaced_and_a_voice_added(self):
        uploads.store(self.root, "cid_1", as_file(speech(7)))
        uploads.store(self.root, "hyur_m_3", as_file(speech(7)))
        lib = self.load()
        self.assertEqual((lib.voices["cid_1"].source, lib.voices["cid_1"].replaces), ("upload", "standin"))
        self.assertEqual([v.id for v in lib.groups["hyur_m"]], ["hyur_m_1", "hyur_m_2", "hyur_m_3"])
        self.assertEqual(lib.voices["hyur_m_3"].replaces, "")       # an extra voice: nothing underneath
        self.assertEqual(lib.resolve(speaker="Cid").voice.id, "cid_1")

    def test_removing_the_upload_brings_the_old_voice_back(self):
        before = self.load()
        dest = uploads.store(self.root, "hyur_m_2", as_file(speech(7)))
        encoded_path(dest).parent.mkdir(parents=True, exist_ok=True)
        encoded_path(dest).write_bytes(b"")
        self.assertTrue(uploads.remove(self.root, "hyur_m_2"))
        self.assertFalse(encoded_path(dest).exists())
        self.assertFalse(uploads.remove(self.root, "hyur_m_2"))
        self.assertEqual(self.load().voices, before.voices)

    def test_a_second_upload_takes_the_place_of_the_first(self):
        uploads.store(self.root, "hyur_m_1", as_file(speech(7)))
        uploads.store(self.root, "hyur_m_1", as_file(speech(9), "FLAC"))
        clips = sorted(p.name for p in (self.root / UPLOADS).iterdir())
        self.assertEqual(clips, ["hyur_m_1.wav"])
        self.assertAlmostEqual(sf.info(str(self.root / UPLOADS / "hyur_m_1.wav")).duration, 9.0, delta=0.2)

    def test_a_bad_file_leaves_everything_as_it_was(self):
        uploads.store(self.root, "hyur_m_1", as_file(speech(7)))
        with self.assertRaises(uploads.ClipError):
            uploads.store(self.root, "hyur_m_1", b"nonsense")
        self.assertAlmostEqual(sf.info(str(self.root / UPLOADS / "hyur_m_1.wav")).duration, 7.0, delta=0.2)

    def test_an_upload_counts_as_finished_once_its_encoded_file_is_newer(self):
        dest = uploads.store(self.root, "hyur_m_1", as_file(speech(7)))
        self.assertFalse(uploads.is_encoded(dest))
        encoded_path(dest).parent.mkdir(parents=True, exist_ok=True)
        encoded_path(dest).write_bytes(b"")
        self.assertTrue(uploads.is_encoded(dest))
        os.utime(dest, (dest.stat().st_atime, encoded_path(dest).stat().st_mtime + 5))     # replaced since
        self.assertFalse(uploads.is_encoded(dest))

    def test_a_changed_voice_is_prepared_and_measured_afresh(self):
        lib = self.load()
        synth = Synthesizer(ToneEngine(), cache_dir=Path(self.tmp.name) / "cache")
        try:
            v = lib.voices["hyur_m_2"]
            synth.calibrate(v, background=False)
            self.assertTrue(synth.has_level(v) and synth.is_prepared(v))
            synth.forget("hyur_m_2")
            self.assertFalse(synth.has_level(v) or synth.is_prepared(v))
        finally:
            synth.shutdown()


if __name__ == "__main__":
    unittest.main()
