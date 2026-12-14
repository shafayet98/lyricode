"""A seekable playback clock and deterministic character reveal timeline."""

from bisect import bisect_right
from dataclasses import dataclass
import re
import time

from .formatting import CodeDocument
from .lyrics import LyricLine
from .models import PlaybackSnapshot, PlaybackState


class PlaybackClock:
    def __init__(self, stale_after: float = 3):
        self.snapshot: PlaybackSnapshot | None = None
        self.stale_after = stale_after
        self.frozen: float | None = None

    def update(self, snapshot: PlaybackSnapshot):
        self.snapshot = snapshot
        self.frozen = None

    def position(self, now: float | None = None) -> float:
        if self.frozen is not None:
            return self.frozen
        snapshot = self.snapshot
        if snapshot is None or snapshot.track is None:
            return 0
        now = time.monotonic() if now is None else now
        elapsed = 0.0
        if snapshot.state is PlaybackState.PLAYING:
            elapsed = min(self.stale_after, max(0, now - snapshot.observed_at_monotonic))
        return min(snapshot.track.duration_seconds, snapshot.position_seconds + elapsed)

    def unavailable(self, now: float | None = None):
        self.frozen = self.position(now)

    def stale(self, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        return self.snapshot is None or now - self.snapshot.observed_at_monotonic > self.stale_after


@dataclass(frozen=True)
class RevealTimeline:
    times: tuple[float, ...]
    unsynced: bool = False

    def revealed(self, position: float) -> int:
        return len(self.times) if self.unsynced else bisect_right(self.times, position)


def build_timeline(document: CodeDocument, lines: tuple[LyricLine, ...], duration: float) -> RevealTimeline:
    if not lines or any(line.start is None for line in lines):
        return RevealTimeline(tuple(0 for _ in document.mapping), unsynced=True)
    character_times: dict[tuple[int, int], float] = {}
    for index, line in enumerate(lines):
        tokens = list(re.finditer(r"\S+", line.text))
        if not tokens:
            continue
        start = line.start
        end = next((other.start for other in lines[index + 1:] if other.start > start), duration)
        # Concurrent lines share the available interval in their source order.
        group = [n for n, other in enumerate(lines) if other.start == start and other.text.strip()]
        window = max(0, end - start)
        if len(group) > 1:
            rank = group.index(index)
            start += window * rank / len(group)
            window /= len(group)
        # A final line or instrumental break should not type across a long silence.
        window = min(window, max(1.2, min(8.0, len(line.text) / 11)))
        weights = [max(1, len(token.group())) + (2 if token.group().endswith((",", ".", "!", "?")) else 0) for token in tokens]
        total = sum(weights)
        consumed = 0.0
        for token, weight in zip(tokens, weights):
            word_start = start + window * consumed / total
            word_window = window * weight / total * 0.9
            for offset in range(len(token.group())):
                character_times[index, token.start() + offset] = word_start + word_window * offset / max(1, len(token.group()))
            consumed += weight
    times = []
    previous = 0.0
    for char in document.mapping:
        at = character_times.get((char.lyric_line, char.source_offset), lines[char.lyric_line].start or 0)
        # A linear document must reveal monotonically, including inserted tokens.
        previous = max(previous, at)
        times.append(previous)
    return RevealTimeline(tuple(times))
