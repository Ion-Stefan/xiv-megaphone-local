import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("derive_voices", ROOT / "tools" / "derive_voices.py")
derive = importlib.util.module_from_spec(spec)
spec.loader.exec_module(derive)


class Plan(unittest.TestCase):
    ROSTER = {"voices": [
        {"id": "hyur_m", "text": "t"},
        {"id": "child_m", "text": "t", "made_from": [{"voice": "hyur_m_2", "raise": 1.2}, {"voice": "hyur_m_1"}]},
        {"id": "child_f", "text": "t", "made_from": [{"voice": "hyur_f_1", "raise": 1.1}]},
    ]}

    def test_one_voice_per_source_numbered_in_order(self):
        self.assertEqual(derive.plan(self.ROSTER), [
            ("child_m_1", "hyur_m_2", 1.2), ("child_m_2", "hyur_m_1", 1.0), ("child_f_1", "hyur_f_1", 1.1)])

    def test_only_narrows_it_down(self):
        self.assertEqual(derive.plan(self.ROSTER, ("child_f",)), [("child_f_1", "hyur_f_1", 1.1)])


class TheRoster(unittest.TestCase):
    """The children's voices that ship with the project can be made again."""

    def test_every_source_recording_exists_and_every_ratio_is_sane(self):
        voices = ROOT / "voices"
        roster = json.loads((voices / "roster.json").read_text("utf-8"))
        todo = derive.plan(roster)
        self.assertEqual({new.rsplit("_", 1)[0] for new, _, _ in todo}, {"child_m", "child_f"})
        for new, source, ratio in todo:
            self.assertIsNotNone(derive.find_clip(voices / "audio", source), f"{new}: no recording of {source}")
            self.assertTrue(derive.LOWEST <= ratio <= derive.HIGHEST, f"{new}: {ratio}")
            self.assertTrue((voices / "audio" / f"{new}.flac").exists(), f"{new} has not been made")


if __name__ == "__main__":
    unittest.main()
