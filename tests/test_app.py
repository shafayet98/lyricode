"""Headless interaction tests using real Textual, never substitute UI stubs."""

import asyncio
import importlib.util
from pathlib import Path
import tempfile
import time
import unittest

from lyricode.config import Settings
from lyricode.lyrics import LyricsResult, parse_lrc
from lyricode.models import PlaybackSnapshot, PlaybackState, Track

HAS_TEXTUAL = importlib.util.find_spec("textual") is not None
if HAS_TEXTUAL:
    from textual.widgets import Input
    from textual.worker import WorkerState
    from lyricode.app import CodeView, ContactScreen, HelpScreen, LyricodeApp


@unittest.skipUnless(HAS_TEXTUAL, "Textual is not installed; install the project dependencies to run UI tests")
class AppTests(unittest.IsolatedAsyncioTestCase):
    def settings(self):
        return Settings(contact="test@example.com")

    async def assert_healthy(self, app):
        failures = [worker for worker in app.workers if worker.state is WorkerState.ERROR]
        self.assertEqual(failures, [])
        self.assertEqual(app.worker_errors, [])

    async def test_demo_typing_pause_seek_styles_themes_and_offset(self):
        app = LyricodeApp(self.settings(), demo=True)
        async with app.run_test(size=(110, 32)) as pilot:
            await pilot.pause(0.1)
            self.assertEqual(app.result.status, "synced")
            app.demo.seek(15)
            app.accept_snapshot(app.demo.snapshot())
            app.tick()
            await pilot.pause()
            self.assertGreater(app.editor.revealed, 0)
            await pilot.press("space")
            await pilot.pause(0.2)
            position = app.clock.position()
            await pilot.pause(0.15)
            self.assertEqual(app.clock.position(), position)
            await pilot.press("right")
            self.assertGreater(app.clock.position(), position + 4)
            await pilot.press("left")
            self.assertLess(app.clock.position(), position + 1)
            original = app.document.text
            await pilot.press("s", "t", "right_square_bracket")
            await pilot.pause()
            self.assertNotEqual(app.document.text, original)
            self.assertEqual(app.settings.theme, "ember")
            self.assertEqual(app.settings.offset, 0.1)
            await pilot.press("0", "f")
            self.assertEqual(app.settings.offset, 0)
            self.assertFalse(app.follow)
            await self.assert_healthy(app)

    async def test_modals_keep_animation_alive_and_input_q_does_not_quit(self):
        app = LyricodeApp(self.settings(), demo=True)
        async with app.run_test() as pilot:
            await pilot.press("question_mark")
            await pilot.pause(0.1)
            self.assertIsInstance(app.screen, HelpScreen)
            await pilot.press("escape", "c")
            await pilot.pause()
            self.assertIsInstance(app.screen, ContactScreen)
            app.screen.query_one(Input).value = ""
            await pilot.press(*"q@example.com")
            self.assertEqual(app.screen.query_one(Input).value, "q@example.com")
            await pilot.press("enter")
            await pilot.pause()
            self.assertEqual(app.settings.contact, "q@example.com")
            await self.assert_healthy(app)

    async def test_korean_and_japanese_demos_localize_text_and_keep_lyrics_in_sync(self):
        examples = (
            ("ko", "창가에", "일시 정지", "키보드 단축키", "연락처"),
            ("ja", "窓辺に", "一時停止中", "キーボード操作", "連絡先"),
        )
        for language, lyric, paused, help_title, contact_title in examples:
            with self.subTest(language=language):
                app = LyricodeApp(Settings(language=language), demo=True)
                async with app.run_test() as pilot:
                    app.demo.seek(5)
                    app.demo.pause()
                    app.accept_snapshot(app.demo.snapshot())
                    app.tick()
                    await pilot.pause()
                    self.assertIn(lyric, app.document.text[:app.editor.revealed])
                    self.assertIn(paused, str(app.labels["status"].content))
                    await pilot.press("question_mark")
                    self.assertIn(help_title, app.screen.query_one(".dialog-title").content)
                    await pilot.press("escape", "c")
                    self.assertIn(contact_title, app.screen.query_one(".dialog-title").content)
                    await self.assert_healthy(app)

    async def test_lyrics_only_starts_hidden_and_toggles_without_restarting(self):
        app = LyricodeApp(self.settings(), demo=True, lyrics_only=True)
        async with app.run_test(size=(46, 18)) as pilot:
            app.demo.seek(15)
            app.demo.pause()
            app.accept_snapshot(app.demo.snapshot())
            await pilot.pause()
            revealed = app.editor.revealed
            self.assertGreater(revealed, 0)
            self.assertTrue(all(not panel.display for panel in app.panels))
            self.assertEqual(app.editor.gutter_width, 0)
            full_height = app.editor.size.height

            await pilot.press("h")
            await pilot.pause()
            self.assertTrue(all(panel.display for panel in app.panels))
            self.assertGreater(app.editor.gutter_width, 0)
            self.assertLess(app.editor.size.height, full_height)

            await pilot.press("h")
            await pilot.pause()
            self.assertTrue(all(not panel.display for panel in app.panels))
            self.assertEqual(app.editor.size.height, full_height)
            self.assertEqual(app.editor.revealed, revealed)
            self.assertIs(app.focused, app.editor)
            await self.assert_healthy(app)

    async def test_narrow_terminal_unicode_long_source_and_scroll(self):
        app = LyricodeApp(self.settings(), demo=True)
        async with app.run_test(size=(46, 18)) as pilot:
            lines = parse_lrc("\n".join(f"[00:{n:02}.00]愛してる we keep a little light inside the window" for n in range(50)))
            app.set_lyrics(LyricsResult("synced", lines))
            app.demo.seek(45)
            app.accept_snapshot(app.demo.snapshot())
            app.tick()
            await pilot.pause()
            self.assertGreater(app.editor.active_row, 30)
            self.assertGreater(app.editor.scroll_y, 0)
            for row in range(app.editor.scrollable_content_region.height):
                self.assertGreaterEqual(app.editor.render_line(row).cell_length, 0)
            await pilot.press("t", "s")
            await pilot.pause()
            await self.assert_healthy(app)

    async def test_backward_seek_and_repeat_retract_future_text(self):
        app = LyricodeApp(self.settings(), demo=True)
        async with app.run_test() as pilot:
            app.demo.seek(60)
            app.accept_snapshot(app.demo.snapshot())
            app.tick()
            count = app.editor.revealed
            app.demo.seek(-50)
            app.accept_snapshot(app.demo.snapshot())
            app.tick()
            self.assertLess(app.editor.revealed, count)
            app.demo.seek(-100)
            app.accept_snapshot(app.demo.snapshot())
            app.tick()
            self.assertEqual(app.editor.revealed, 0)

    async def test_large_negative_offset_explains_blank_editor_and_reset_reveals_lyrics(self):
        settings = self.settings()
        settings.offset = -23.9
        app = LyricodeApp(settings, demo=True)
        async with app.run_test() as pilot:
            app.demo.seek(15)
            app.demo.pause()
            app.accept_snapshot(app.demo.snapshot())
            app.tick()
            notice = app.labels["empty"]
            self.assertTrue(notice.display)
            self.assertIn("Press 0 to reset", str(notice.content))
            self.assertEqual(app.editor.revealed, 0)

            await pilot.press("0")
            await pilot.pause()
            self.assertEqual(app.settings.offset, 0)
            self.assertGreater(app.editor.revealed, 0)
            self.assertFalse(notice.display)

    async def test_track_change_discards_a_late_lyrics_response(self):
        first = Track("a", "First", "Artist", "Album", 100)
        second = Track("b", "Second", "Artist", "Album", 100)
        queue = asyncio.Queue()
        queue.put_nowait(first)

        class Playback:
            async def watch(self, interval):
                while True:
                    track = await queue.get()
                    yield PlaybackSnapshot(PlaybackState.PLAYING, track, 10, time.monotonic(), 0)

        class Repository:
            async def lookup(self, track, refresh=False):
                if track.id == "a":
                    try:
                        await asyncio.sleep(0.2)
                    except asyncio.CancelledError:
                        pass  # Simulate a provider that finishes despite cancellation.
                return LyricsResult("synced", parse_lrc(f"[00:01.00]{track.title} original words"))

            async def close(self):
                pass

        app = LyricodeApp(self.settings(), spotify=Playback(), repository=Repository())
        async with app.run_test() as pilot:
            await pilot.pause(0.05)
            queue.put_nowait(second)
            await pilot.pause(0.4)
            self.assertIn("Second", app.document.text)
            self.assertNotIn("First", app.document.text)
            await self.assert_healthy(app)

    async def test_instrumental_missing_and_unsynced_states(self):
        app = LyricodeApp(self.settings(), demo=True)
        async with app.run_test() as pilot:
            app.set_lyrics(LyricsResult("instrumental", message="Instrumental"))
            await pilot.pause()
            self.assertTrue(app.labels["empty"].display)
            self.assertEqual(app.document.text, "")
            app.set_lyrics(LyricsResult("missing", message="No matching lyrics"))
            self.assertEqual(app.document.text, "")
            from lyricode.lyrics import LyricLine
            app.set_lyrics(LyricsResult("unsynced", (LyricLine("All these original words"),)))
            app.tick()
            self.assertEqual(app.editor.revealed, len(app.document.text))
            await self.assert_healthy(app)

    async def test_first_run_contact_can_be_dismissed_without_network(self):
        class Playback:
            async def watch(self, interval):
                yield PlaybackSnapshot(PlaybackState.NOT_RUNNING, None, 0, time.monotonic(), 0)
                await asyncio.Event().wait()

        class Repository:
            async def lookup(self, *args, **kwargs):
                raise AssertionError("No track should mean no lyrics request")

            async def close(self):
                pass

        app = LyricodeApp(Settings(), spotify=Playback(), repository=Repository())
        async with app.run_test() as pilot:
            await pilot.pause()
            self.assertIsInstance(app.screen, ContactScreen)
            await pilot.press("escape")
            await pilot.pause()
            self.assertNotIsInstance(app.screen, ContactScreen)
            await self.assert_healthy(app)

    async def test_style_key_reaches_object_functional_and_hybrid_and_wraps(self):
        app = LyricodeApp(self.settings(), demo=True)
        async with app.run_test() as pilot:
            app.demo.seek(30)
            app.demo.pause()
            app.accept_snapshot(app.demo.snapshot())
            await pilot.press("s", "s", "s")
            self.assertEqual(app.settings.formatting.style, "object")
            self.assertIn("when(", app.document.text)
            self.assertIn(") {", app.document.text)
            await pilot.press("s")
            self.assertEqual(app.settings.formatting.style, "functional")
            self.assertIn("\n    => ", app.document.text)
            self.assertNotIn("{", app.document.text)
            self.assertGreater(app.editor.revealed, 0)
            await pilot.press("s")
            self.assertEqual(app.settings.formatting.style, "hybrid")
            hybrid = app.document
            self.assertIn("when(", hybrid.text)
            await pilot.press("t", "left")
            app.reformat()
            self.assertEqual(app.document, hybrid)
            await pilot.press("s")
            self.assertEqual(app.settings.formatting.style, "flow")
            await self.assert_healthy(app)
