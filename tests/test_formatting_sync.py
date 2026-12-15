from dataclasses import replace
import random
import unittest

from lyricode.formatting import FormatOptions, STYLES, format_lyrics, lexical_words
from lyricode.lyrics import LyricLine, parse_lrc
from lyricode.models import PlaybackSnapshot, PlaybackState, Track
from lyricode.sync import PlaybackClock, build_timeline


class FormattingTests(unittest.TestCase):
    def test_every_style_preserves_exact_source_characters_and_order(self):
        lines = (
            "when you're here, I'm home", "we don't lose our way!", "", "愛してる toujours, café.",
            "조용한 말도 빛날 수 있어!", "心が響く、ふたりの物語。", "you’re lyin' by the window",
        )
        for style in STYLES:
            document = format_lyrics(lines, FormatOptions(style=style))
            original = "".join(char.char for char in document.mapping if not char.inserted)
            self.assertEqual(original, "".join(c for line in lines for c in line if not c.isspace()))
            self.assertEqual(document.text, "".join(item.char for item in document.mapping))
            for item in document.mapping:
                if not item.inserted:
                    self.assertEqual(item.char, lines[item.lyric_line][item.source_offset])

    def test_blocks_use_existing_words_and_balanced_delimiters(self):
        document = format_lyrics(("when the lights come home", "I feel a quiet glow"))
        self.assertIn("when (the.lights.come.home) {\n    ", document.text)
        self.assertEqual(document.text.count("{"), document.text.count("}"))
        self.assertEqual(document.text.count("("), document.text.count(")"))
        self.assertNotIn("return", document.text)
        self.assertNotIn("when", format_lyrics(("I feel a quiet glow",)).text)

    def test_lexical_case_contractions_and_repetitions_are_preserved(self):
        words = lexical_words("I'm don't you’re lyin' I I 愛してる")
        self.assertEqual(words, ["I'm", "don't", "you’re", "lyin'", "I", "I", "愛してる"])

    def test_rules_are_configurable(self):
        options = FormatOptions(style="minimal", joiner="::", semicolons=False)
        self.assertEqual(format_lyrics(("I feel the light",), options).text, "I::feel::the::light")
        self.assertEqual(format_lyrics(("", " "), options).text, "")

    def test_generated_phrases_preserve_mapping_across_styles(self):
        rng = random.Random(42)
        vocabulary = ["I", "when", "if", "love", "we're", "can't", "lyin'", "you’re", "光", "café", "hello,", "home!"]
        for _ in range(80):
            lines = tuple(" ".join(rng.choices(vocabulary, k=rng.randrange(1, 15))) for _ in range(rng.randrange(1, 8)))
            for style in STYLES:
                doc = format_lyrics(lines, FormatOptions(style=style))
                recovered = "".join(item.char for item in doc.mapping if not item.inserted)
                self.assertEqual(recovered, "".join("".join(line.split()) for line in lines))

    def test_object_style_uses_dotted_calls_and_two_line_blocks(self):
        lines = (
            "and darling you're all the morning light",
            "when you stand beside the window",
            "I'm holding every little spark",
            "we're making mornings glow",
            "", "yeah love is all the light we need",
            "and I found it there beside the door",
        )
        document = format_lyrics(lines, FormatOptions(style="object"))
        self.assertEqual(document.text, (
            "and.darling(you're.all.the.morning.light);\n\n"
            "when(you.stand.beside.the.window) {\n"
            "    I'm.holding.every.little.spark;\n"
            "    we're.making.mornings.glow;\n}\n\n"
            "yeah.love.is(all.the.light.we.need);\n\n"
            "and.I.found(it.there.beside.the.door);"
        ))

    def test_functional_style_uses_heads_arrows_and_arguments(self):
        lines = (
            "and darling you're all the morning light",
            "when you stand beside the window",
            "I'm holding every little spark",
            "we're making mornings glow",
            "", "yeah love is all the light we need",
            "and I found it there beside the door",
            "it isn't too hard to know", "we're coming home",
        )
        document = format_lyrics(lines, FormatOptions(style="functional"))
        self.assertEqual(document.text, (
            "and(darling) => you're.all.the.morning.light;\n\n"
            "when(you.stand.beside.the.window)\n"
            "    => I'm.holding.every.little.spark\n"
            "    => we're.making.mornings.glow;\n\n"
            "yeah(love) => is.all.the.light.we.need;\n\n"
            "and.I.found(it, there.beside.the.door);\n\n"
            "it.isn't.too.hard.to.know\n    => we're.coming.home;"
        ))

    def test_expressive_blocks_respect_stanzas_and_configured_length(self):
        lines = ("when the morning comes", "we keep a quiet light", "", "another story starts today")
        for style in ("object", "functional"):
            document = format_lyrics(lines, FormatOptions(style=style, block_body_lines=1, indent_width=2, semicolons=False))
            self.assertIn("\n  " + ("=> " if style == "functional" else "") + "we.keep.a.quiet.light", document.text)
            self.assertIn("\n\nanother.story", document.text)
            self.assertNotIn(";", document.text)
            isolated = format_lyrics(("when the morning comes",), FormatOptions(style=style))
            self.assertEqual(isolated.text, "when(the.morning.comes);")

    def test_object_and_functional_predicates_are_configurable(self):
        line = ("I paint a window beside the road",)
        plain = format_lyrics(line, FormatOptions(style="object", call_verbs=())).text
        called = format_lyrics(line, FormatOptions(style="object", call_verbs=("paint",))).text
        self.assertEqual(plain, "I.paint.a.window(beside.the.road);")
        self.assertEqual(called, "I.paint(a.window.beside.the.road);")

    def test_expressive_styles_group_plain_verses_and_repeated_lines(self):
        lines = (
            "Cold air through the window",
            "Silver on the pavement, rain in the gutters",
            "Shadows across the street",
            "", "Stay near me tonight", "Stay near me tonight!",
            "", "Every time the pavement glows", "New colors spill across the street",
        )
        object_code = format_lyrics(lines, FormatOptions(style="object")).text
        self.assertIn("Cold.air(through.the.window) {\n    Silver.on.the.pavement, rain.in.the.gutters;", object_code)
        self.assertIn("Stay.near(me.tonight) ↻ {\n    Stay.near.me.tonight!;\n}", object_code)
        self.assertIn("Every.time(the.pavement.glows) {", object_code)

        functional_code = format_lyrics(lines, FormatOptions(style="functional")).text
        self.assertIn("Cold.air(through.the.window)\n    => Silver.on.the.pavement, rain.in.the.gutters", functional_code)
        self.assertIn("Stay.near(me.tonight) ↻\n    => Stay.near.me.tonight!;", functional_code)
        self.assertIn("Every.time(the.pavement.glows)\n    => New.colors", functional_code)

    def test_hybrid_varies_the_first_group_and_keeps_each_layout_balanced(self):
        lines = ("when you stand beside the window", "I'm holding every little spark", "we're making mornings glow")
        options = FormatOptions(style="hybrid", indent_width=2)
        variants = set()
        for seed in range(24):
            doc = format_lyrics(lines, options, variation_seed=seed)
            self.assertEqual(doc, format_lyrics(lines, options, variation_seed=seed))
            self.assertEqual(doc.text.count("{"), doc.text.count("}"))
            self.assertEqual(doc.text.count("("), doc.text.count(")"))
            variants.add((" {" in doc.text, "\n  => " in doc.text, "\n    => " in doc.text))
        self.assertEqual(variants, {
            (True, False, False), (False, True, False), (False, True, True), (True, True, True),
        })

    def test_hybrid_varies_repeated_groups_without_dropping_the_lyrics(self):
        lines = ("Stay near me tonight", "Stay near me tonight!", "") * 6
        doc = format_lyrics(lines, FormatOptions(style="hybrid"), variation_seed=7)
        groups = doc.text.split("\n\n")
        self.assertEqual(len(groups), 6)
        self.assertTrue(all("↻" in group for group in groups))
        self.assertTrue(all(left != right for left, right in zip(groups, groups[1:])))
        source = "".join(item.char for item in doc.mapping if not item.inserted)
        self.assertEqual(source, "StaynearmetonightStaynearmetonight!" * 6)


class LRCTests(unittest.TestCase):
    def test_repeated_timestamps_offset_sorting_and_blank_lines(self):
        lines = parse_lrc("[ar:Someone]\n[offset:-500]\n[00:20.50][00:03.250]Repeat me\n[00:05.00]\n[00:01.00]First\ninvalid")
        self.assertEqual([(line.start, line.text) for line in lines], [(0.5, "First"), (2.75, "Repeat me"), (4.5, ""), (20, "Repeat me")])

    def test_enhanced_lrc_markers_are_not_lyric_words(self):
        lines = parse_lrc("[00:02.50]<00:02.50>You're <00:03.00>home")
        self.assertEqual(lines, (LyricLine("You're home", 2.5),))

    def test_malformed_and_metadata_only_input_is_empty(self):
        self.assertEqual(parse_lrc("[ar:Artist]\n[00:99.00]invalid\nplain text"), ())


class SynchronisationTests(unittest.TestCase):
    def setUp(self):
        self.track = Track("a", "Song", "Artist", "Album", 120)
        self.lines = parse_lrc("[00:05.00]I feel a little light\n[00:10.00]when you come home\n[00:15.00]we begin again\n[00:20.00]")
        self.document = format_lyrics(tuple(line.text for line in self.lines))
        self.timeline = build_timeline(self.document, self.lines, 120)

    def snapshot(self, position, observed, state=PlaybackState.PLAYING, track=None):
        return PlaybackSnapshot(state, track or self.track, position, observed, 0.1)

    def test_typing_is_progressive_and_does_not_accumulate_drift(self):
        self.assertEqual(self.timeline.revealed(4.99), 0)
        self.assertGreater(self.timeline.revealed(5.1), 0)
        self.assertLess(self.timeline.revealed(5.1), self.timeline.revealed(7))
        self.assertEqual(self.timeline.revealed(20), len(self.document.text))
        self.assertEqual(self.timeline.times, tuple(sorted(self.timeline.times)))

    def test_forward_backward_seek_repeat_and_offset(self):
        late = self.timeline.revealed(16)
        early = self.timeline.revealed(6)
        self.assertGreater(late, early)
        self.assertEqual(self.timeline.revealed(0), 0)
        self.assertGreaterEqual(self.timeline.revealed(6 + 0.5), early)
        self.assertLessEqual(self.timeline.revealed(6 - 0.5), early)

    def test_pause_resume_and_stale_observations(self):
        clock = PlaybackClock(stale_after=3)
        clock.update(self.snapshot(10, 100))
        self.assertEqual(clock.position(101), 11)
        self.assertEqual(clock.position(110), 13)
        self.assertTrue(clock.stale(110))
        clock.update(self.snapshot(11.5, 102, PlaybackState.PAUSED))
        self.assertEqual(clock.position(110), 11.5)
        clock.update(self.snapshot(11.5, 111))
        self.assertEqual(clock.position(112), 12.5)
        clock.unavailable(112)
        self.assertEqual(clock.position(150), 12.5)
        clock.update(self.snapshot(2, 151, track=replace(self.track, id="b")))
        self.assertEqual(clock.position(151), 2)

    def test_long_instrumental_gap_finishes_typing_promptly(self):
        lines = (LyricLine("a quiet word", 1), LyricLine("then we return", 100))
        document = format_lyrics(tuple(line.text for line in lines))
        timeline = build_timeline(document, lines, 120)
        count = timeline.revealed(10)
        self.assertEqual(count, timeline.revealed(99))
        self.assertGreater(count, 0)

    def test_equal_timestamps_remain_ordered_and_visible(self):
        lines = (LyricLine("first voice", 5), LyricLine("second voice", 5), LyricLine("together", 10))
        document = format_lyrics(tuple(line.text for line in lines))
        timeline = build_timeline(document, lines, 20)
        self.assertEqual(timeline.times, tuple(sorted(timeline.times)))
        self.assertGreater(timeline.revealed(9.99), document.text.index("second"))

    def test_unsynced_lyrics_show_full_text_without_inventing_sync(self):
        lines = (LyricLine("I feel the light"),)
        document = format_lyrics(tuple(line.text for line in lines))
        timeline = build_timeline(document, lines, 100)
        self.assertTrue(timeline.unsynced)
        self.assertEqual(timeline.revealed(-10), len(document.text))

    def test_expressive_multiline_blocks_keep_timing_and_seek_mapping(self):
        for style in ("object", "functional", "hybrid"):
            document = format_lyrics(tuple(line.text for line in self.lines), FormatOptions(style=style))
            timeline = build_timeline(document, self.lines, 120)
            self.assertEqual(timeline.times, tuple(sorted(timeline.times)))
            self.assertEqual(timeline.revealed(4.99), 0)
            self.assertNotIn("we.begin", document.text[:timeline.revealed(14.99)])
            self.assertIn("we.begin.again", document.text[:timeline.revealed(19.99)])
            self.assertEqual(timeline.revealed(30), len(document.text))

    def test_repeat_body_waits_for_its_own_timestamp(self):
        lines = parse_lrc("[00:05.00]Stay near me tonight\n[00:10.00]Stay near me tonight!")
        for style in ("object", "functional", "hybrid"):
            document = format_lyrics(tuple(line.text for line in lines), FormatOptions(style=style))
            timeline = build_timeline(document, lines, 20)
            before = document.text[:timeline.revealed(9.99)]
            self.assertIn("↻", before)
            self.assertNotIn("Stay.near.me.tonight!", before)
            self.assertIn("Stay.near.me.tonight!", document.text[:timeline.revealed(19)])
