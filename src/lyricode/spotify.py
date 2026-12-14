"""Read-only, asynchronous local Spotify integration. No network access."""

import asyncio
from importlib.resources import files
import json
import math
from pathlib import Path
import re
import sys
import time
from typing import AsyncIterator

from .models import PlaybackSnapshot, PlaybackState, Track


class SpotifyError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Expected a number")
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError("Expected a finite, non-negative number")
    return result


def parse_snapshot(raw: str, started: float, finished: float) -> PlaybackSnapshot:
    """Validate the bridge protocol; never leave stale metadata on a failed read."""
    try:
        data = json.loads(raw)
        state = PlaybackState(data["state"])
        position = _number(data["position_seconds"])
        track_data = data["track"]
        track = None
        if track_data is not None:
            for key in ("id", "title", "artist", "album"):
                if not isinstance(track_data[key], str):
                    raise ValueError("Expected track text")
            if not track_data["id"]:
                raise ValueError("Missing track identity")
            track = Track(
                id=track_data["id"], title=track_data["title"],
                artist=track_data["artist"], album=track_data["album"],
                duration_seconds=_number(track_data["duration_seconds"]),
            )
            position = min(position, track.duration_seconds)
        if state is PlaybackState.NOT_RUNNING and track is not None:
            raise ValueError("Closed Spotify cannot have a track")
        if state in (PlaybackState.PLAYING, PlaybackState.PAUSED) and track is None:
            raise ValueError("Active playback needs a track")
        if track is None and position != 0:
            raise ValueError("Position without a track")
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        raise SpotifyError("invalid_response", "Spotify returned an invalid playback snapshot.") from exc
    return PlaybackSnapshot(state, track, position, (started + finished) / 2, finished - started)


def _script_error(stderr: str) -> SpotifyError:
    # Match error codes, rather than localised macOS error descriptions.
    codes = re.findall(r"\((-?\d+)\)", stderr)
    code = codes[-1] if codes else None
    if code == "-1743":
        return SpotifyError(
            "permission_denied",
            "Allow your terminal to read Spotify in System Settings > Privacy & Security > Automation, then retry.",
        )
    if code in ("-2701", "-1728", "-600"):
        return SpotifyError("temporarily_unavailable", "Spotify changed or closed during the read; retrying is safe.")
    if code == "-1712":
        return SpotifyError("timeout", "Spotify did not respond to AppleScript in time.")
    return SpotifyError("applescript_error", stderr.strip() or "AppleScript failed without an error message.")


class SpotifyClient:
    def __init__(self, *, timeout: float = 5.0, app_path: Path | None = None):
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be positive and finite")
        self.timeout = timeout
        self.app_path = app_path

    def _script(self) -> str:
        if sys.platform != "darwin":
            raise SpotifyError("unsupported_platform", "Spotify AppleScript integration requires macOS.")
        candidates = [self.app_path] if self.app_path else [
            Path("/Applications/Spotify.app"), Path.home() / "Applications/Spotify.app",
        ]
        app = next((p for p in candidates if p.is_dir()), None)
        if app is None:
            raise SpotifyError("not_installed", "Install Spotify in /Applications or ~/Applications first.")
        escaped = str(app.resolve()).replace("\\", "\\\\").replace('"', '\\"')
        return files("lyricode").joinpath("playback.applescript").read_text().replace("__SPOTIFY_APP__", escaped)

    async def read(self) -> PlaybackSnapshot:
        script = self._script()
        started = time.monotonic()
        try:
            process = await asyncio.create_subprocess_exec(
                "/usr/bin/osascript", "-", stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
        except OSError as exc:
            raise SpotifyError("launch_failed", "Could not start /usr/bin/osascript.") from exc
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(script.encode()), self.timeout)
        except (TimeoutError, asyncio.CancelledError) as exc:
            # Cancellation and timeouts must not leave osascript children running.
            if process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
            await process.communicate()
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise SpotifyError("timeout", "Spotify did not respond in time; open Spotify and retry.") from exc
        finished = time.monotonic()
        if process.returncode:
            raise _script_error(stderr.decode(errors="replace"))
        return parse_snapshot(stdout.decode(errors="replace"), started, finished)

    async def watch(self, interval: float = 0.5) -> AsyncIterator[PlaybackSnapshot | SpotifyError]:
        """Poll sequentially, retaining no previous position or track metadata."""
        if not math.isfinite(interval) or interval < 0.1:
            raise ValueError("interval must be finite and at least 0.1 seconds")
        while True:
            started = time.monotonic()
            try:
                yield await self.read()
            except SpotifyError as exc:
                yield exc
            await asyncio.sleep(max(0, interval - (time.monotonic() - started)))
