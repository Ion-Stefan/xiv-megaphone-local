import json
import tempfile
import unittest
from pathlib import Path

from megaphone_tts.voices import VoiceLibrary

ROSTER = {
    "voices": [
        {"id": "hyur_m", "kind": "pool", "race": "Hyur", "gender": "male", "text": "t"},
        {"id": "hyur_f", "kind": "pool", "race": "Hyur", "gender": "female", "text": "t"},
        {"id": "lalafell_m", "kind": "pool", "race": "Lalafell", "gender": "male", "text": "t"},
        {"id": "child_m", "kind": "pool", "archetype": "child", "gender": "male", "borrow": "lalafell_m", "text": "t"},
        {"id": "elder_m", "kind": "pool", "archetype": "elder", "gender": "male", "text": "t"},
        {"id": "thancred", "kind": "named", "speakers": ["thancred"], "text": "t"},
        {"id": "dragon", "kind": "pool", "archetype": "dragon", "text": "t"},
        {"id": "narrator", "kind": "pool", "archetype": "narrator", "text": "t"},
        {"id": "unrecorded", "kind": "named", "speakers": ["nobody"], "text": "t"},
    ]
}
RULES = {
    "default": "narrator",
    "speakers": {"midgardsormr": "dragon"},
    "name_patterns": [{"pattern": "dragon", "voice": "dragon"}],
    "model_chara": {"1234": "dragon"},
}
CLIPS = ["hyur_m_1", "hyur_m_2", "hyur_m_3", "hyur_f_1", "lalafell_m_1", "elder_m_1", "thancred_1", "dragon_1", "narrator_1"]


class Resolve(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        (root / "audio").mkdir()
        (root / "roster.json").write_text(json.dumps(ROSTER))
        (root / "rules.json").write_text(json.dumps(RULES))
        for clip in CLIPS:
            (root / "audio" / f"{clip}.mp3").write_bytes(b"")
        cls.lib = VoiceLibrary.load(root)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def voice(self, **kw):
        return self.lib.resolve(**kw)

    def test_entries_without_clips_are_left_out(self):
        self.assertNotIn("unrecorded", self.lib.groups)
        self.assertEqual(len(self.lib.groups["hyur_m"]), 3)

    def test_named_character_gets_their_own_voice(self):
        r = self.voice(speaker="Thancred", race="Hyur", gender="Male")
        self.assertEqual(r.voice.group, "thancred")

    def test_race_and_gender_pick_the_pool(self):
        self.assertEqual(self.voice(speaker="Guard", race="Hyur", gender="Female").voice.group, "hyur_f")
        self.assertEqual(self.voice(speaker="Guard", race="Lalafell", gender="Male").voice.group, "lalafell_m")

    def test_the_same_npc_always_sounds_the_same(self):
        first = self.voice(speaker="Storm Private", race="Hyur", gender="Male").voice.id
        for _ in range(5):
            self.assertEqual(self.voice(speaker="Storm Private", race="Hyur", gender="Male").voice.id, first)

    def test_a_crowd_does_not_share_one_voice(self):
        ids = {self.voice(speaker=f"Citizen {n}", race="Hyur", gender="Male").voice.id for n in range(40)}
        self.assertEqual(ids, {"hyur_m_1", "hyur_m_2", "hyur_m_3"})

    def test_preset_override_beats_everything(self):
        r = self.voice(speaker="Thancred", race="Hyur", gender="Male", overrides={"thancred": "lalafell_m"})
        self.assertEqual(r.voice.group, "lalafell_m")
        self.assertTrue(r.reason.startswith("override:"))

    def test_rules_file_names_patterns_and_model_ids(self):
        self.assertEqual(self.voice(speaker="Midgardsormr").voice.group, "dragon")
        self.assertEqual(self.voice(speaker="Elder Dragon").voice.group, "dragon")
        self.assertEqual(self.voice(speaker="???", model_chara_id=1234).voice.group, "dragon")

    def test_child_body_type_borrows_the_lalafell_clips(self):
        r = self.voice(speaker="Urchin", race="Hyur", gender="Male", body_type="Child")
        self.assertEqual(r.voice.group, "child_m")
        self.assertEqual(r.voice.path.name, "lalafell_m_1.mp3")

    def test_what_the_game_calls_a_child_or_teenager_is_understood(self):
        # TextToTalk says "Youth" for the game's child body; the app sends it in lower case.
        for body in ("Youth", "youth", "Child"):
            r = self.voice(speaker="Honoroit", race="Elezen", gender="Male", body_type=body)
            self.assertEqual((r.voice.group, r.reason), ("child_m", "body:child"), body)

    def test_the_old_get_the_elder_voices_and_adults_their_race(self):
        for body in ("Elder", "elder", "Elderly"):
            r = self.voice(speaker="Old Man", race="Hyur", gender="Male", body_type=body)
            self.assertEqual((r.voice.group, r.reason), ("elder_m", "body:elder"), body)
        r = self.voice(speaker="Guard", race="Hyur", gender="Male", body_type="Adult")
        self.assertEqual(r.voice.group, "hyur_m")

    def test_titles_in_front_of_a_name_are_ignored(self):
        for speaker in ("Ser Thancred", "Count Thancred de Fortemps", "Archbishop Thancred VII", "King Thancred"):
            self.assertEqual(self.voice(speaker=speaker).voice.group, "thancred", speaker)

    def test_unknown_race_falls_back_to_gender_then_default(self):
        self.assertEqual(self.voice(speaker="Stranger", race="Unknown", gender="Female").voice.group, "hyur_f")
        self.assertEqual(self.voice(speaker="").voice.group, "narrator")


class OwnRecordings(unittest.TestCase):
    """voices/custom/<name>.wav is the voice of the speaker called <name>, whatever else claims the name."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "audio").mkdir()
        (root / "custom").mkdir()
        (root / "roster.json").write_text(json.dumps(ROSTER))
        (root / "rules.json").write_text(json.dumps(RULES))
        for clip in CLIPS:
            (root / "audio" / f"{clip}.mp3").write_bytes(b"")
        for name in ("thancred", "midgardsormr", "edmont"):
            (root / "custom" / f"{name}.wav").write_bytes(b"")
            (root / "custom" / f"{name}.txt").write_text("t")
        self.lib = VoiceLibrary.load(root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_it_wins_over_a_named_voice_of_the_roster(self):
        self.assertEqual(self.lib.resolve(speaker="Thancred").voice.id, "custom:thancred")

    def test_it_wins_over_a_speaker_rule(self):
        self.assertEqual(self.lib.resolve(speaker="Midgardsormr").voice.id, "custom:midgardsormr")

    def test_it_is_found_behind_a_title_and_a_family_name(self):
        self.assertEqual(self.lib.resolve(speaker="Count Edmont de Fortemps").voice.id, "custom:edmont")

    def test_other_speakers_are_not_affected(self):
        self.assertEqual(self.lib.resolve(speaker="Elder Dragon").voice.group, "dragon")
        self.assertEqual(self.lib.resolve(speaker="Guard", race="Hyur", gender="Male").voice.group, "hyur_m")


if __name__ == "__main__":
    unittest.main()
