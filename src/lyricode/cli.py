"""Launch the editor, offline demo, formatting preview or playback diagnostics."""

import argparse
import asyncio
import json
import math
from pathlib import Path
import sys

from .config import Settings, THEME_NAMES, default_config_path, load_settings, save_settings
from .formatting import STYLES
from .models import PlaybackSnapshot
from .spotify import SpotifyClient, SpotifyError


def _interval(value: str) -> float:
    try:
        result = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("interval must be a number") from exc
    if not math.isfinite(result) or result < 0.1:
        raise argparse.ArgumentTypeError("interval must be finite and at least 0.1 seconds")
    return result


def _clock(seconds: float) -> str:
    minutes, remainder = divmod(int(seconds), 60)
    return f"{minutes}:{remainder:02d}"


def render_snapshot(snapshot: PlaybackSnapshot) -> str:
    if snapshot.track is None:
        return "Spotify is closed. Open it to begin." if snapshot.state.value == "not_running" else "Spotify is stopped. No current track."
    track = snapshot.track
    return (
        f"{snapshot.state.value.upper()} | {track.title} — {track.artist} | {track.album} | "
        f"{_clock(snapshot.position_seconds)} / {_clock(track.duration_seconds)}"
    )


def _emit(event: PlaybackSnapshot | SpotifyError, as_json: bool) -> None:
    if as_json:
        data = {"error": {"code": event.code, "message": str(event)}} if isinstance(event, SpotifyError) else event.to_dict()
        print(json.dumps(data, ensure_ascii=False), flush=True)
    else:
        # Metadata must not inject terminal escape sequences or extra lines.
        text = f"{event.code}: {event}" if isinstance(event, SpotifyError) else render_snapshot(event)
        text = "".join(char if char.isprintable() else " " for char in text)
        print(text, flush=True)


async def _run(args: argparse.Namespace) -> int:
    client = SpotifyClient()
    if args.once:
        try:
            event = await client.read()
        except SpotifyError as exc:
            _emit(exc, args.json)
            return 1
        _emit(event, args.json)
        return 0
    async for event in client.watch(args.interval):
        _emit(event, args.json)
    return 0


async def _run_app(settings: Settings, path: Path, demo: bool) -> int:
    try:
        from .app import LyricodeApp
    except ModuleNotFoundError as exc:
        print(f"Missing dependency: {exc.name}. Run: .venv/bin/python -m pip install -e .", file=sys.stderr)
        return 2
    app = LyricodeApp(settings, config_path=path, demo=demo)
    try:
        await app.run_async()
    finally:
        if app.repository:
            await app.repository.close()
        try:
            await asyncio.to_thread(save_settings, path, settings)
        except OSError:
            print("Could not save preferences; check config file permissions.", file=sys.stderr)
    return 0


def _preview(path: Path, settings: Settings) -> int:
    from rich.console import Console
    from rich.text import Text
    from .formatting import format_lyrics
    from .lyrics import parse_lrc
    from .themes import PALETTES, highlight_line
    text = path.read_text(encoding="utf-8")
    lrc = parse_lrc(text)
    lines = tuple(line.text for line in lrc) if lrc else tuple(text.splitlines())
    document = format_lyrics(lines, settings.formatting)
    palette = PALETTES[settings.theme]
    console = Console()
    for number, line in enumerate(document.text.split("\n"), 1):
        row = Text(f"{number:4}  ", style=palette.muted)
        row.append_text(highlight_line(line, palette))
        console.print(row, soft_wrap=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Spotify lyrics, written as source code. Local macOS terminal app.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--demo", action="store_true", help="Run the original offline demo; no Spotify or network needed")
    modes.add_argument("--preview", type=Path, metavar="FILE", help="Print a syntax preview of a local text or LRC file")
    modes.add_argument("--diagnose", action="store_true", help="Print playback snapshots instead of opening the editor")
    parser.add_argument("--once", action="store_true", help="Read one snapshot and exit")
    parser.add_argument("--json", action="store_true", help="Emit one JSON object per snapshot or error")
    parser.add_argument("--interval", type=_interval, metavar="SECONDS", help="Playback polling interval (default: 0.5)")
    parser.add_argument("--config", type=Path, help="Path to a TOML preferences file")
    parser.add_argument("--contact", help="Email or project URL sent only to LRCLIB to identify the client")
    parser.add_argument("--theme", choices=THEME_NAMES)
    parser.add_argument("--style", choices=STYLES)
    parser.add_argument("--offset", type=float, metavar="SECONDS", help="Timing correction; positive reveals earlier")
    parser.add_argument("--offline", action="store_true", help="Use cached lyrics only")
    args = parser.parse_args(argv)
    try:
        path = (args.config or default_config_path()).expanduser()
        settings = load_settings(path)
        for argument, field in (("contact", "contact"), ("theme", "theme"), ("offset", "offset"), ("interval", "poll_interval")):
            value = getattr(args, argument)
            if value is not None:
                setattr(settings, field, value)
        if args.offline:
            settings.offline = True
        if args.style:
            from dataclasses import replace
            settings.formatting = replace(settings.formatting, style=args.style)
        settings.validate()
        args.interval = settings.poll_interval
        if args.once or args.json or args.diagnose:
            return asyncio.run(_run(args))
        if args.preview:
            return _preview(args.preview, settings)
        return asyncio.run(_run_app(settings, path, args.demo))
    except (ValueError, TypeError, OSError) as exc:
        print(f"lyricode: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 0
    except BrokenPipeError:
        return 0
