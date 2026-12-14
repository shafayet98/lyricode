"""LRCLIB retrieval, conservative recording matching, LRC parsing and SQLite cache."""

import asyncio
from dataclasses import dataclass, replace
from email.utils import parsedate_to_datetime
import hashlib
import json
import math
from pathlib import Path
import random
import re
import sqlite3
import time
import unicodedata

import httpx

from .config import valid_contact
from .models import Track


@dataclass(frozen=True)
class LyricLine:
    text: str
    start: float | None = None


@dataclass(frozen=True)
class LyricsResult:
    status: str
    lines: tuple[LyricLine, ...] = ()
    message: str = ""
    source: str = "LRCLIB"
    retry_after: float | None = None


TIMESTAMP = re.compile(r"\[(\d{1,3}):([0-5]\d(?:[.,]\d{1,3})?)\]")


def parse_lrc(text: str) -> tuple[LyricLine, ...]:
    """Expand repeated timestamps, honour file offsets and retain timed blanks."""
    offsets = re.findall(r"\[offset:\s*([+-]?\d{1,9})\s*\]", text, re.IGNORECASE)
    offset = int(offsets[-1]) / 1000 if offsets else 0
    lines = []
    for raw in text.splitlines():
        matches = list(TIMESTAMP.finditer(raw))
        if not matches:
            continue
        # Line-level LRC is the timing contract. Enhanced-LRC timing markers are
        # metadata, not words, and can be ignored for our estimated word timeline.
        lyric = TIMESTAMP.sub("", raw)
        lyric = re.sub(r"<\d{1,3}:[0-5]\d(?:[.,]\d{1,3})?>", "", lyric).strip()
        for match in matches:
            start = int(match[1]) * 60 + float(match[2].replace(",", ".")) + offset
            lines.append(LyricLine(lyric, max(0, start)))
    return tuple(sorted(lines, key=lambda line: line.start))


def decode_record(record: dict | None, *, source: str = "LRCLIB") -> LyricsResult:
    if record is None:
        return LyricsResult("missing", message="No matching lyrics on LRCLIB.", source=source)
    if record.get("instrumental") is True:
        return LyricsResult("instrumental", message="Instrumental · let the music speak.", source=source)
    synced = record.get("syncedLyrics")
    if isinstance(synced, str):
        lines = parse_lrc(synced)
        if any(line.text for line in lines):
            return LyricsResult("synced", lines, "Line synced · word timing estimated", source)
    plain = record.get("plainLyrics")
    if isinstance(plain, str) and plain.strip():
        return LyricsResult("unsynced", tuple(LyricLine(line) for line in plain.splitlines()), "Unsynced lyrics · full text shown", source)
    return LyricsResult("missing", message="This recording has no usable lyrics on LRCLIB.", source=source)


def normalise(text: str) -> str:
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))


def signature(track: Track) -> str:
    data = [normalise(track.title), normalise(track.artist), normalise(track.album), round(track.duration_seconds, 2)]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def matches_record(record: object, track: Track) -> bool:
    if not isinstance(record, dict):
        return False
    if not all(isinstance(record.get(key), str) for key in ("trackName", "artistName", "albumName")):
        return False
    duration = record.get("duration")
    if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration):
        return False
    return (
        normalise(record["trackName"]) == normalise(track.title)
        and normalise(record["artistName"]) == normalise(track.artist)
        and abs(duration - track.duration_seconds) <= 2
    )


def choose_record(records: list, track: Track) -> dict | None:
    matches = [record for record in records if matches_record(record, track)]
    album_matches = [record for record in matches if normalise(record["albumName"]) == normalise(track.album)]
    if album_matches:
        matches = album_matches
    # Duplicate identical content is harmless; differing versions are ambiguous.
    unique = {}
    for record in matches:
        content = json.dumps([record.get("instrumental"), record.get("syncedLyrics"), record.get("plainLyrics")])
        unique[content] = record
    return next(iter(unique.values())) if len(unique) == 1 else None


@dataclass(frozen=True)
class CacheEntry:
    record: dict | None
    expires: float


class LyricsCache:
    """Open short-lived connections in worker threads; cache errors are nonfatal."""
    def __init__(self, path: Path):
        self.path = path

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=1)
        try:
            connection.execute("CREATE TABLE IF NOT EXISTS lyrics_v1 (signature TEXT PRIMARY KEY, payload TEXT NOT NULL, expires REAL NOT NULL)")
        except sqlite3.Error:
            connection.close()
            raise
        return connection

    def get(self, key: str) -> CacheEntry | None:
        connection = self._connect()
        try:
            row = connection.execute("SELECT payload, expires FROM lyrics_v1 WHERE signature = ?", (key,)).fetchone()
            if row:
                record = json.loads(row[0])
                if (record is None or isinstance(record, dict)) and isinstance(row[1], (int, float)) and math.isfinite(row[1]):
                    return CacheEntry(record, row[1])
            return None
        finally:
            connection.close()

    def put(self, key: str, record: dict | None):
        result = decode_record(record)
        lifetime = 86400 if result.status == "missing" else 30 * 86400
        connection = self._connect()
        try:
            with connection:
                connection.execute("INSERT OR REPLACE INTO lyrics_v1 VALUES (?, ?, ?)", (key, json.dumps(record, ensure_ascii=False), time.time() + lifetime))
        finally:
            connection.close()


class FetchFailure(Exception):
    def __init__(self, message: str, retry_after: float = 30):
        super().__init__(message)
        self.retry_after = retry_after


def retry_delay(value: str | None, default: float = 5) -> float:
    if value:
        try:
            seconds = float(value)
            if math.isfinite(seconds):
                return max(0, seconds)
        except ValueError:
            try:
                return max(0, parsedate_to_datetime(value).timestamp() - time.time())
            except (ValueError, TypeError, OverflowError):
                pass
    return default


class LyricsRepository:
    def __init__(self, cache: LyricsCache, contact: str, *, offline: bool = False, client: httpx.AsyncClient | None = None):
        self.cache, self.contact, self.offline = cache, contact, offline
        self.client = client or httpx.AsyncClient(
            base_url="https://lrclib.net", timeout=httpx.Timeout(10, connect=5),
            follow_redirects=False, trust_env=False,
        )
        self._lock = asyncio.Lock()
        self._next_request = 0.0

    async def close(self):
        await self.client.aclose()

    async def _request(self, endpoint: str, params: dict) -> object | None:
        # The lock covers the HTTP response and retry gate. Even cancelled track
        # lookups cannot launch overlapping requests or bypass Retry-After.
        async with self._lock:
            remaining = self._next_request - time.monotonic()
            if remaining > 1:
                raise FetchFailure("LRCLIB is cooling down; lyrics will retry automatically.", remaining)
            if remaining > 0:
                await asyncio.sleep(remaining)
            self._next_request = time.monotonic() + 0.3
            try:
                response = await self.client.get(endpoint, params=params, headers={"User-Agent": f"Lyricode/0.2.0 ({self.contact})"})
            except httpx.HTTPError as exc:
                self._next_request = time.monotonic() + 5
                raise FetchFailure("LRCLIB is unreachable. Check your connection; retrying automatically.", 10) from exc
            if response.status_code == 404:
                return None
            if response.status_code in (429, 503):
                delay = retry_delay(response.headers.get("Retry-After"))
                delay += random.uniform(0, min(2, delay * 0.2))
                self._next_request = time.monotonic() + delay
                raise FetchFailure("LRCLIB is busy; respecting its retry delay.", max(1, delay))
            if response.status_code != 200:
                raise FetchFailure(f"LRCLIB returned HTTP {response.status_code}. Retrying automatically.")
            if "application/json" not in response.headers.get("content-type", "").lower():
                raise FetchFailure("LRCLIB returned an unexpected response format.")
            if len(response.content) > 2_000_000:
                raise FetchFailure("LRCLIB response was too large.")
            try:
                return response.json()
            except ValueError as exc:
                raise FetchFailure("LRCLIB returned invalid JSON.") from exc

    async def lookup(self, track: Track, *, refresh: bool = False) -> LyricsResult:
        key = signature(track)
        entry = None
        cache_warning = ""
        try:
            entry = await asyncio.to_thread(self.cache.get, key)
        except (OSError, sqlite3.Error, ValueError):
            cache_warning = " · cache unavailable"
        if entry and not refresh and (entry.expires > time.time() or self.offline):
            return decode_record(entry.record, source="offline cache" if self.offline else "cache")
        if self.offline:
            return LyricsResult("missing", message="No cached lyrics for this recording. Offline mode is on.")
        if not valid_contact(self.contact):
            return LyricsResult("error", message="Set your LRCLIB contact email or project URL in settings (c).")

        params = {"track_name": track.title, "artist_name": track.artist, "album_name": track.album}
        if 1 <= track.duration_seconds <= 3600:
            params["duration"] = round(track.duration_seconds, 3)
        try:
            record = await self._request("/api/get", params)
            if record is not None and not matches_record(record, track):
                record = None
            if record is None:
                candidates = await self._request("/api/search", {"track_name": track.title, "artist_name": track.artist})
                if candidates is not None and not isinstance(candidates, list):
                    raise FetchFailure("LRCLIB returned invalid search results.")
                record = choose_record(candidates or [], track)
        except FetchFailure as exc:
            if entry and entry.record is not None:
                cached = decode_record(entry.record, source="offline cache")
                return replace(cached, message=cached.message + " · LRCLIB unavailable", retry_after=exc.retry_after)
            return LyricsResult("error", message=str(exc), retry_after=exc.retry_after)
        try:
            await asyncio.to_thread(self.cache.put, key, record)
        except (OSError, sqlite3.Error, ValueError):
            cache_warning = " · cache unavailable"
        result = decode_record(record)
        return replace(result, message=result.message + cache_warning)
