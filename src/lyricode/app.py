"""Textual code editor surface. I/O and lyric timing live in separate modules."""

import asyncio
from bisect import bisect_right
from dataclasses import replace
from functools import partial
from math import ceil
from pathlib import Path
from random import getrandbits
import time

from rich.cells import cell_len
from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.geometry import Size
from textual.screen import ModalScreen
from textual.scroll_view import ScrollView
from textual.strip import Strip
from textual.widgets import Button, Input, Static
from textual.worker import Worker, WorkerState

from .config import Settings, THEME_NAMES, save_settings, valid_contact
from .demo import DemoPlayback
from .formatting import CodeDocument, STYLES, format_lyrics
from .i18n import translate
from .lyrics import LyricsCache, LyricsRepository, LyricsResult, signature
from .models import PlaybackSnapshot
from .spotify import SpotifyClient, SpotifyError
from .sync import PlaybackClock, RevealTimeline, build_timeline
from .themes import PALETTES, Palette, highlight_line


def label(text: str) -> str:
    return "".join(char if char.isprintable() else " " for char in text)


def clock_text(seconds: float) -> str:
    minutes, seconds = divmod(int(max(0, seconds)), 60)
    return f"{minutes}:{seconds:02d}"


class CodeView(ScrollView, can_focus=True):
    """Render only the visible rows, retaining all revealed source in the document."""
    DEFAULT_CSS = """
    CodeView { height: 1fr; padding: 1 2; scrollbar-size: 1 1; }
    CodeView.lyrics-only { scrollbar-size: 0 0; }
    CodeView:focus { border: none; }
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.document = CodeDocument("", ())
        self.palette = PALETTES["midnight"]
        self.source_lines = [""]
        self.rich_lines = [Text("")]
        self.starts = [0]
        self.revealed = 0
        self.cursor_on = True
        self.active_row = 0
        self.number_width = 6

    @property
    def gutter_width(self) -> int:
        return 0 if self.has_class("lyrics-only") else self.number_width

    def set_document(self, document: CodeDocument, palette: Palette):
        self.document, self.palette = document, palette
        self.source_lines = document.text.split("\n")
        self.rich_lines = [highlight_line(line, palette) for line in self.source_lines]
        self.starts = [0]
        for line in self.source_lines[:-1]:
            self.starts.append(self.starts[-1] + len(line) + 1)
        self.number_width = max(4, len(str(len(self.source_lines)))) + 2
        self.revealed = 0
        self.active_row = 0
        self.styles.background = palette.background
        self.styles.scrollbar_color = palette.muted
        self.styles.scrollbar_background = palette.background
        self.update_reveal(0, True, False)
        self.refresh()

    def update_reveal(self, count: int, cursor_on: bool, follow: bool):
        count = max(0, min(count, len(self.document.text)))
        row = min(len(self.starts) - 1, max(0, bisect_right(self.starts, count) - 1))
        changed = count != self.revealed or cursor_on != self.cursor_on
        self.revealed, self.cursor_on, self.active_row = count, cursor_on, row
        width = max((cell_len(line) for line in self.source_lines[:row + 1]), default=0) + self.gutter_width + 2
        self.virtual_size = Size(max(self.size.width, width), row + 1)
        if follow:
            column = cell_len(self.source_lines[row][:max(0, count - self.starts[row])])
            self.scroll_to(
                x=max(0, column - max(1, self.scrollable_content_region.width - self.gutter_width) + 2),
                y=max(0, row - max(1, int(self.scrollable_content_region.height * 0.65))),
                animate=False, force=True,
            )
        if changed:
            self.refresh()

    def render_line(self, y: int) -> Strip:
        width = self.scrollable_content_region.width
        row = y + int(self.scroll_y)
        palette = self.palette
        if row > self.active_row or row >= len(self.source_lines):
            return Strip.blank(width, Style(bgcolor=palette.background))
        active = row == self.active_row
        style = Style(color=palette.foreground, bgcolor=palette.active if active else palette.background)
        gutter_width = self.gutter_width
        visible = max(0, min(len(self.source_lines[row]), self.revealed - self.starts[row]))
        code = self.rich_lines[row][:visible]
        if active:
            code.append("▏" if self.cursor_on else " ", style=palette.accent)
        code.stylize(Style(bgcolor=style.bgcolor))
        body = Strip(list(Segment.apply_style(code.render(self.app.console), style)))
        content_width = max(0, width - gutter_width)
        body = body.crop(int(self.scroll_x), int(self.scroll_x) + content_width).extend_cell_length(content_width, style)
        if not gutter_width:
            return body
        number = Text(f"{row + 1:>{gutter_width - 2}}  ", style=Style(color=palette.accent if active else palette.muted, bgcolor=style.bgcolor))
        prefix = Strip(list(Segment.apply_style(number.render(self.app.console), number.style)))
        return Strip.join([prefix, body]).crop(0, width).extend_cell_length(width, style)


class HelpScreen(ModalScreen):
    BINDINGS = [("escape", "dismiss", "Close"), ("enter", "dismiss", "Close"), ("q", "dismiss", "Close")]

    def __init__(self, language: str = "en"):
        super().__init__()
        self.translate = partial(translate, language)

    def compose(self) -> ComposeResult:
        t = self.translate
        keys = (
            ("t", "Cycle midnight / ember / phosphor"),
            ("s", "Cycle flow / minimal / cascade / object / functional / hybrid"),
            ("[ ]", "Adjust timing by − / + 0.1 seconds"),
            ("0", "Reset timing offset"),
            ("f", "Toggle following the typing cursor"),
            ("h", "Toggle lyrics-only view"),
            ("↑ ↓ PgUp PgDn", "Scroll the source"),
            ("r", "Retry lyrics / refresh this recording"),
            ("o", "Toggle offline cache mode"),
            ("c", "Set LRCLIB contact email or project URL"),
            ("q", "Quit"),
        )
        with Vertical(id="dialog"):
            yield Static(t("LYRICODE / KEYBOARD"), classes="dialog-title", markup=False)
            yield Static(
                "\n".join(f"{key}   {t(description)}" for key, description in keys)
                + f"\n\n{t('DEMO ONLY')}\nSpace   {t('Pause / resume')}    ← →   {t('Seek 5 seconds')}\n\n"
                + t("Positive offset reveals earlier. Word timings are estimated from LRC line timestamps. Control live playback in Spotify.")
                + f"\n\n{t('Escape or Enter to return.')}", markup=False,
            )


class ContactScreen(ModalScreen[str | None]):
    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, contact: str, language: str = "en"):
        super().__init__()
        self.contact = contact
        self.translate = partial(translate, language)

    def compose(self) -> ComposeResult:
        t = self.translate
        with Vertical(id="dialog"):
            yield Static(t("LRCLIB / CLIENT CONTACT"), classes="dialog-title", markup=False)
            yield Static(t("Use an email or project URL. Saved locally and sent only to LRCLIB to identify this app. No account is needed."), markup=False)
            yield Input(self.contact, placeholder=t("Email address or https://project-url"), id="contact")
            yield Static("", id="contact-error", markup=False)
            yield Button(t("Save contact"), id="save", variant="primary")
            yield Button(t("Cancel"), id="cancel")

    def on_mount(self):
        self.query_one(Input).focus()

    def action_cancel(self):
        self.dismiss(None)

    @on(Input.Submitted)
    def submit_input(self):
        self.save()

    @on(Button.Pressed)
    def button_pressed(self, event: Button.Pressed):
        self.action_cancel() if event.button.id == "cancel" else self.save()

    def save(self):
        value = self.query_one(Input).value.strip()
        if not valid_contact(value):
            self.query_one("#contact-error", Static).update(self.translate("Enter a valid email address or project URL."))
            return
        self.dismiss(value)


class LyricodeApp(App):
    TITLE = "Lyricode"
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    Screen { background: #0c0e14; color: #d7dce5; }
    #top { height: 7; padding: 1 3 0 3; background: #141923; }
    #brand { height: 1; }
    #song { height: 3; padding-top: 1; }
    #tab { height: 2; padding: 0 3; background: #141923; }
    #empty { height: 7; content-align: center middle; padding: 1 3; color: #69758c; }
    #status { height: 1; padding: 0 3; background: #141923; }
    #keys { height: 2; padding: 0 3; background: #141923; }
    HelpScreen, ContactScreen { align: center middle; background: #000000aa; }
    #dialog { width: 68; height: auto; max-height: 95%; padding: 2 3; background: #18202d; border: round #8194b8; overflow-y: auto; }
    .dialog-title { color: #8ab4f8; text-style: bold; margin-bottom: 1; }
    #contact { margin-top: 1; }
    #contact-error { height: auto; color: #ed8796; }
    #dialog Button { margin-top: 1; width: 100%; }
    """
    BINDINGS = [
        Binding("ctrl+c", "quit", "Quit", priority=True), Binding("q", "quit", "Quit"),
        Binding("t", "cycle_theme", "Theme"), Binding("s", "cycle_style", "Syntax"),
        Binding("left_square_bracket", "offset(-0.1)", "Later"), Binding("right_square_bracket", "offset(0.1)", "Earlier"),
        Binding("0", "reset_offset", "Reset offset"), Binding("f", "follow", "Follow"),
        Binding("r", "retry", "Retry"), Binding("o", "offline", "Offline"),
        Binding("c", "contact", "Contact"), Binding("question_mark", "help", "Help"),
        Binding("h", "lyrics_only", "Lyrics only"),
        Binding("space", "demo_pause", show=False),
        Binding("left", "demo_seek(-5)", show=False), Binding("right", "demo_seek(5)", show=False),
    ]

    def __init__(self, settings: Settings, *, config_path: Path | None = None, demo: bool = False, lyrics_only: bool = False, repository: LyricsRepository | None = None, spotify: SpotifyClient | None = None):
        super().__init__()
        self.settings = settings
        self.translate = partial(translate, settings.language)
        self.config_path = config_path
        self.demo = DemoPlayback(settings.language) if demo else None
        self.repository = repository
        self.spotify = spotify or SpotifyClient()
        self.clock = PlaybackClock(stale_after=max(3, settings.poll_interval * 3))
        self.result = LyricsResult("waiting", message="Open Spotify and play a song to begin.")
        self.document = CodeDocument("", ())
        self.timeline = RevealTimeline(())
        self.track_key = None
        self.variation_seed = getrandbits(64)
        self.generation = 0
        self.loading = False
        self.retry_at: float | None = None
        self.playback_error = ""
        self.follow = True
        self.lyrics_only = lyrics_only
        self._last_paint = None
        self._save_lock = asyncio.Lock()
        self.worker_errors: list[BaseException] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="top"):
            yield Static("", id="brand", markup=False)
            yield Static("", id="song", markup=False)
        yield Static("", id="tab", markup=False)
        yield Static("", id="empty", markup=False)
        yield CodeView(id="editor")
        yield Static("", id="status", markup=False)
        yield Static("", id="keys", markup=False)

    def on_mount(self):
        # Keep references to the editor screen while a modal is on top of it.
        self.editor_screen = self.screen
        self.editor = self.query_one(CodeView)
        self.labels = {key: self.query_one(f"#{key}", Static) for key in ("brand", "song", "tab", "empty", "status", "keys")}
        self.panels = [self.query_one(selector) for selector in ("#top", "#tab", "#status", "#keys")]
        if self.repository is None and self.demo is None:
            self.repository = LyricsRepository(LyricsCache(Path(self.settings.cache_path).expanduser()), self.settings.contact, offline=self.settings.offline)
        self.apply_theme()
        self.apply_lyrics_only()
        self.editor.focus()
        self.set_interval(1 / 30, self.tick)
        self.run_worker(self.poll_playback(), group="playback", exit_on_error=False)
        if not self.demo and not self.settings.offline and not self.settings.contact:
            self.call_after_refresh(self.action_contact)

    async def on_unmount(self):
        self.workers.cancel_all()
        if self.repository:
            await self.repository.close()

    @on(Worker.StateChanged)
    def worker_changed(self, event: Worker.StateChanged):
        if event.state is WorkerState.ERROR:
            self.worker_errors.append(event.worker.error)
            if event.worker.group == "lyrics":
                self.loading = False
                self.set_lyrics(LyricsResult("error", message="Lyrics could not be loaded. Press r to retry."))
            elif event.worker.group == "playback":
                self.clock.unavailable()
                self.playback_error = "Playback monitor stopped. Restart Lyricode to reconnect."
            self.log.error(event.worker.error)

    async def poll_playback(self):
        if self.demo:
            while True:
                self.accept_snapshot(self.demo.snapshot())
                await asyncio.sleep(0.1)
        else:
            async for event in self.spotify.watch(self.settings.poll_interval):
                if isinstance(event, SpotifyError):
                    self.clock.unavailable()
                    self.playback_error = str(event)
                else:
                    self.accept_snapshot(event)

    def accept_snapshot(self, snapshot: PlaybackSnapshot):
        self.clock.update(snapshot)
        self.playback_error = ""
        key = (snapshot.track.id, signature(snapshot.track)) if snapshot.track else None
        if key == self.track_key:
            return
        self.track_key = key
        self.variation_seed = getrandbits(64)
        self.generation += 1
        self.retry_at = None
        self.loading = False
        self.workers.cancel_group(self, "lyrics")
        self.result = LyricsResult("waiting", message="Open Spotify and play a song to begin.")
        self.document = CodeDocument("", ())
        self.timeline = RevealTimeline(())
        self.editor.set_document(self.document, PALETTES[self.settings.theme])
        self.editor.scroll_home(animate=False)
        self._last_paint = None
        if snapshot.track:
            if self.demo:
                self.set_lyrics(self.demo.lyrics)
            else:
                self.start_lookup()

    def start_lookup(self, *, refresh: bool = False):
        snapshot = self.clock.snapshot
        if self.demo or not snapshot or not snapshot.track or not self.repository:
            return
        self.generation += 1
        self.loading = True
        self.retry_at = None
        self.run_worker(self.fetch_lyrics(snapshot.track, self.generation, refresh), group="lyrics", exclusive=True, exit_on_error=False)

    async def fetch_lyrics(self, track, generation: int, refresh: bool):
        result = await self.repository.lookup(track, refresh=refresh)
        if generation != self.generation:
            return
        self.loading = False
        self.set_lyrics(result)
        if result.retry_after is not None:
            self.retry_at = time.monotonic() + max(1, result.retry_after)

    def set_lyrics(self, result: LyricsResult):
        self.result = result
        self.reformat()

    def reformat(self):
        lines = tuple(line.text for line in self.result.lines)
        self.document = format_lyrics(lines, self.settings.formatting, variation_seed=self.variation_seed)
        duration = self.clock.snapshot.track.duration_seconds if self.clock.snapshot and self.clock.snapshot.track else 0
        self.timeline = build_timeline(self.document, self.result.lines, duration)
        self.editor.set_document(self.document, PALETTES[self.settings.theme])
        self._last_paint = None
        self.tick()

    def apply_theme(self):
        palette = PALETTES[self.settings.theme]
        self.editor_screen.styles.background = palette.background
        self.editor_screen.styles.color = palette.foreground
        for panel in self.panels:
            panel.styles.background = palette.surface
        brand = Text("●  L Y R I C O D E", style=f"bold {palette.accent}")
        brand.append("     " + self.translate("Your playlist, in source code."), style=palette.muted)
        self.labels["brand"].update(brand)
        self.editor.set_document(self.document, palette)
        self._last_paint = None

    def tick(self):
        if not self.is_mounted:
            return
        now = time.monotonic()
        position = self.clock.position(now)
        lyric_position = position + self.settings.offset
        revealed = self.timeline.revealed(lyric_position)
        intro_wait = None
        if self.timeline.times and not revealed:
            intro_wait = ceil(self.timeline.times[0] - lyric_position)
        blinking = int(now * 2) % 2 == 0
        view = self.editor
        # Scroll only when text changes; blinking must not fight manual scrolling.
        view.update_reveal(revealed, blinking, self.follow and revealed != view.revealed)
        snapshot = self.clock.snapshot
        palette = PALETTES[self.settings.theme]
        track = snapshot.track if snapshot else None
        t = self.translate
        state = t(snapshot.state.value.upper().replace("_", " ") if snapshot else "WAITING")
        if self.demo:
            state = f"{t('DEMO')} · {state}"
        if self.playback_error or (snapshot and self.clock.stale(now)):
            state = t("RECONNECTING")
        if self.retry_at and now >= self.retry_at and not self.loading:
            self.start_lookup()

        paint_key = (state, int(position), intro_wait, self.settings.theme, self.settings.formatting.style, self.settings.offset, self.loading, self.result, self.playback_error, self.follow, self.settings.offline)
        if paint_key == self._last_paint:
            return
        self._last_paint = paint_key
        song = Text(label(track.title) if track else t("Waiting for the first note"), style=f"bold {palette.foreground}")
        song.append("\n" + (f"{label(track.artist)}  /  {label(track.album)}" if track else t("Spotify desktop → local playback → lyrical source")), style=palette.muted)
        self.labels["song"].update(song)
        tab = Text("  ● now_playing.lyric", style=palette.accent)
        tab.append(f"    {self.settings.formatting.style}   /   {self.settings.theme}", style=palette.muted)
        self.labels["tab"].update(tab)

        duration = track.duration_seconds if track else 0
        bar_width = max(5, min(24, self.size.width // 6))
        filled = round(bar_width * min(1, position / duration)) if duration else 0
        status = Text(f"{state}  ", style=palette.connector)
        status.append("━" * filled, style=palette.accent)
        status.append("─" * (bar_width - filled), style=palette.muted)
        status.append(f"  {clock_text(position)} / {clock_text(duration)}", style=palette.foreground)
        status.append(f"   {self.settings.offset:+.1f}s", style=palette.accent)
        self.labels["status"].update(status)

        message = self.playback_error or ("Fetching lyrics from LRCLIB…" if self.loading else self.result.message)
        message = " · ".join(t(part) for part in message.split(" · "))
        if self.result.status in ("synced", "unsynced") and not self.loading and not self.playback_error:
            message += f" · {t(self.result.source)}"
        if self.settings.offline:
            message += f" · {t('OFFLINE')}"
        if not self.follow:
            message += f" · {t('free scroll')}"
        keys = Text(label(message), style=palette.muted)
        keys.append("\n")
        for key, description in (("h", "hide UI"), ("t", "theme"), ("s", "syntax"), ("[ ]", "timing"), ("0", "reset"), ("f", "follow"), ("?", "help"), ("q", "quit")):
            keys.append(key, style=f"bold {palette.accent}")
            keys.append(f" {t(description)}   ", style=palette.muted)
        self.labels["keys"].update(keys)
        empty = self.labels["empty"]
        empty.display = not self.document.text or (intro_wait is not None and not self.lyrics_only)
        if empty.display:
            notice = label(message)
            if self.loading and not self.playback_error:
                notice = t("Fetching lyrics from LRCLIB…")
            elif intro_wait is not None and not self.playback_error:
                notice = t("Lyrics start in {seconds}s of playback.", seconds=intro_wait)
                if self.settings.offset:
                    notice += "\n" + t("Press 0 to reset the {offset:+.1f}s timing offset.", offset=self.settings.offset)
            empty.update(Text(notice, style=palette.foreground, justify="center"))

    def persist(self):
        if self.config_path:
            self.run_worker(self._persist(), group="settings", exit_on_error=False)

    async def _persist(self):
        async with self._save_lock:
            try:
                await asyncio.to_thread(save_settings, self.config_path, self.settings)
            except OSError:
                self.notify(self.translate("Could not save preferences. Current settings still work."), severity="warning")

    def action_cycle_theme(self):
        self.settings.theme = THEME_NAMES[(THEME_NAMES.index(self.settings.theme) + 1) % len(THEME_NAMES)]
        self.apply_theme()
        self.persist()

    def action_cycle_style(self):
        style = STYLES[(STYLES.index(self.settings.formatting.style) + 1) % len(STYLES)]
        self.settings.formatting = replace(self.settings.formatting, style=style)
        self.reformat()
        self.persist()

    def action_offset(self, delta: float):
        self.settings.offset = round(max(-30, min(30, self.settings.offset + delta)), 1)
        self.persist()

    def action_reset_offset(self):
        self.settings.offset = 0
        self.persist()

    def action_follow(self):
        self.follow = not self.follow
        if self.follow:
            self.editor.update_reveal(self.timeline.revealed(self.clock.position() + self.settings.offset), True, True)

    def apply_lyrics_only(self):
        for panel in self.panels:
            panel.display = not self.lyrics_only
        self.editor.set_class(self.lyrics_only, "lyrics-only")
        self._last_paint = None
        self.editor.refresh()

    def action_lyrics_only(self):
        self.lyrics_only = not self.lyrics_only
        self.apply_lyrics_only()
        self.tick()

    def action_retry(self):
        if self.demo:
            self.demo.seek(-self.demo.position())
        else:
            self.start_lookup(refresh=True)

    def action_offline(self):
        self.settings.offline = not self.settings.offline
        if self.repository:
            self.repository.offline = self.settings.offline
        self.start_lookup()
        self.persist()

    def action_help(self):
        self.push_screen(HelpScreen(self.settings.language))

    def action_contact(self):
        def accepted(contact: str | None):
            if contact:
                self.settings.contact = contact
                if self.repository:
                    self.repository.contact = contact
                self.persist()
                self.start_lookup()
        self.push_screen(ContactScreen(self.settings.contact, self.settings.language), accepted)

    def action_demo_pause(self):
        if self.demo:
            self.demo.pause()
            self.accept_snapshot(self.demo.snapshot())

    def action_demo_seek(self, delta: float):
        if self.demo:
            self.demo.seek(delta)
            self.accept_snapshot(self.demo.snapshot())
