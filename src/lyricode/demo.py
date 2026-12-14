"""Original, synthetic demo lyrics. No network or Spotify interaction."""

import time

from .lyrics import LyricsResult, parse_lrc
from .models import PlaybackSnapshot, PlaybackState, Track


DEMO_TRACK = Track("lyricode:demo", "A light in the terminal", "Lyricode · original demo", "Local sessions", 72)
DEMO_LRC = """[00:02.00] I leave a light inside the window
[00:07.00] and you bring the morning home
[00:12.00] when the city falls asleep
[00:16.00] we keep a little dream awake
[00:21.00]
[00:24.00] your heart is all the sound I need
[00:29.00] and every quiet word can glow
[00:34.00] I don't need a map to find you
[00:39.00] you're the place I call my own
[00:44.00]
[00:47.00] if the stars forget to shine
[00:51.00] we will make a softer light
[00:56.00] let the silence hold us closer
[01:01.00] and our story fill the night
[01:07.00]
"""
DEMO_LYRICS = LyricsResult("synced", parse_lrc(DEMO_LRC), "Original demo · word timing estimated", "local demo")


class DemoPlayback:
    def __init__(self):
        self.anchor = time.monotonic()
        self.base = 0.0
        self.paused = False

    def position(self):
        elapsed = 0 if self.paused else time.monotonic() - self.anchor
        return (self.base + elapsed) % DEMO_TRACK.duration_seconds

    def pause(self):
        self.base = self.position()
        self.anchor = time.monotonic()
        self.paused = not self.paused

    def seek(self, delta: float):
        self.base = max(0, min(DEMO_TRACK.duration_seconds - 0.01, self.position() + delta))
        self.anchor = time.monotonic()

    def snapshot(self):
        return PlaybackSnapshot(PlaybackState.PAUSED if self.paused else PlaybackState.PLAYING, DEMO_TRACK, self.position(), time.monotonic(), 0)
