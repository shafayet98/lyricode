"""Playback data shared by integration, synchronisation and rendering."""

from dataclasses import asdict, dataclass
from enum import Enum


class PlaybackState(str, Enum):
    PLAYING = "playing"
    PAUSED = "paused"
    STOPPED = "stopped"
    NOT_RUNNING = "not_running"


@dataclass(frozen=True)
class Track:
    id: str
    title: str
    artist: str
    album: str
    duration_seconds: float


@dataclass(frozen=True)
class PlaybackSnapshot:
    state: PlaybackState
    track: Track | None
    position_seconds: float
    observed_at_monotonic: float
    read_latency_seconds: float

    def to_dict(self) -> dict:
        result = asdict(self)
        result["state"] = self.state.value
        return result
