import unittest

from megaphone_tts import textproc


class Normalize(unittest.TestCase):
    def test_empty_text_means_nothing_to_say(self):
        self.assertEqual(textproc.normalize(""), "")
        self.assertEqual(textproc.normalize("   "), "")

    def test_typographic_characters_become_plain_ones(self):
        out = textproc.normalize("\u201cWell met,\u201d she said\u2026 \u2018Indeed.\u2019")
        self.assertNotIn("\u201c", out)
        self.assertNotIn("\u2018", out)
        self.assertIn("Well met", out)

    def test_links_are_not_read_out(self):
        out = textproc.normalize("See https://example.com/a/b?c=d for details.")
        self.assertNotIn("example.com", out)
        self.assertIn("for details", out)


class Chat(unittest.TestCase):
    """What players type is turned into something that can be said."""

    def say(self, text: str) -> str:
        return textproc.normalize(text, chat=True)

    def test_shorthand_is_spelled_out(self):
        self.assertEqual(self.say("brb 2 min"), "be right back 2 min")
        self.assertEqual(self.say("gg ty all"), "good game thank you all")

    def test_faces_are_not_read_out(self):
        self.assertEqual(self.say("brb 2 min, grabbing food :)"), "be right back 2 min, grabbing food")
        self.assertEqual(self.say("nice pull:D"), "nice pull")
        self.assertEqual(self.say("that was close xD ^^"), "that was close")
        self.assertEqual(self.say("gg <3"), "good game")
        self.assertEqual(self.say("wiped again T_T. one more?"), "wiped again. one more?")
        self.assertEqual(self.say(":)"), "")

    def test_ratios_times_and_plain_words_survive(self):
        self.assertEqual(self.say("the ratio is 2:3"), "the ratio is 2:3")
        self.assertEqual(self.say("meet at 10:30"), "meet at 10:30")
        self.assertEqual(self.say("stack on D: marker"), "stack on D: marker")

    def test_npc_lines_are_left_alone(self):
        self.assertEqual(textproc.normalize("gg, said nobody :)"), "gg, said nobody:)")


class Chunk(unittest.TestCase):
    def test_nothing_in_nothing_out(self):
        self.assertEqual(textproc.chunk(""), [])
        self.assertEqual(textproc.chunk("   "), [])

    def test_short_line_is_one_unit(self):
        self.assertEqual(textproc.chunk("Well met, adventurer."), ["Well met, adventurer."])

    def test_no_words_are_lost_or_reordered(self):
        text = ("The Garleans crossed the river at dawn. We must warn the Flame General! "
                "Take the eastern road, keep to the trees, and do not stop for anyone. Understood?")
        units = textproc.chunk(text, max_chars=80, first_max_chars=40)
        self.assertGreater(len(units), 1)
        self.assertEqual(" ".join(units).split(), text.split())

    def test_units_respect_the_limit(self):
        text = "word " * 200
        for unit in textproc.chunk(text.strip() + ".", max_chars=120, first_max_chars=60):
            self.assertLessEqual(len(unit), 120)

    def test_tiny_fragments_are_merged_forward(self):
        units = textproc.chunk("Hm. Oh! I had not considered that possibility before now.", min_chars=12)
        self.assertTrue(all(len(u) >= 12 for u in units), units)


class WholeLines(unittest.TestCase):
    """What a streaming engine gets: one take per line."""

    LINE = ("If you've come to join the cavalry, I'd suggest you speak with someone who gives a fig. "
            "I'm here on Clan Centurio business.")

    def test_a_dialogue_line_is_one_take_however_many_sentences_it_has(self):
        self.assertEqual(textproc.chunk(self.LINE, max_chars=300, whole=True), [self.LINE])
        short = "Hm. Oh! Very well. Off you go."
        self.assertEqual(textproc.chunk(short, max_chars=300, whole=True), [short])

    def test_a_very_long_line_is_cut_into_even_parts_at_sentence_ends(self):
        sentences = [f"This is sentence number {n} of a rather long speech by the Admiral." for n in range(1, 11)]
        text = " ".join(sentences)
        units = textproc.chunk(text, max_chars=300, whole=True)
        self.assertEqual(" ".join(units), text)
        self.assertEqual(len(units), 3)
        for unit in units:
            self.assertLessEqual(len(unit), 300)
            self.assertTrue(unit.endswith("."))
        self.assertLess(max(map(len, units)) - min(map(len, units)), 140)

    def test_no_short_afterthought_at_the_end(self):
        text = " ".join(["The Garleans crossed the river at dawn and burned the bridge behind them."] * 4) + " Go."
        units = textproc.chunk(text, max_chars=300, whole=True)
        self.assertGreater(len(units[-1]), 60)
        self.assertEqual(" ".join(units), text)


if __name__ == "__main__":
    unittest.main()
