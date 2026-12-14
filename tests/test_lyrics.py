import asyncio
from dataclasses import replace
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest

import httpx

from lyricode.lyrics import LyricsCache, LyricsRepository, choose_record, decode_record, retry_delay, signature
from lyricode.models import Track


TRACK = Track("test:1", "A test song", "A test artist", "A test album", 120)
RECORD = {
    "id": 1, "trackName": TRACK.title, "artistName": TRACK.artist,
    "albumName": TRACK.album, "duration": 120, "instrumental": False,
    "syncedLyrics": "[00:05.00]An original phrase\n[00:10.00]Another original phrase",
    "plainLyrics": "An original phrase\nAnother original phrase",
}


class MatchingTests(unittest.TestCase):
    def test_rejects_wrong_recordings_and_ambiguous_matches(self):
        wrong = {**RECORD, "duration": 170}
        self.assertIsNone(choose_record([wrong], TRACK))
        self.assertIsNone(choose_record([RECORD, {**RECORD, "syncedLyrics": "[00:01]Different words"}], TRACK))
        self.assertEqual(choose_record([RECORD, wrong], TRACK), RECORD)
        self.assertEqual(choose_record([RECORD, RECORD], TRACK), RECORD)

    def test_prefers_matching_album(self):
        alternative = {**RECORD, "albumName": "Another version", "syncedLyrics": "[00:01]Different words"}
        self.assertEqual(choose_record([alternative, RECORD], TRACK), RECORD)

    def test_decodes_distinct_availability_states(self):
        self.assertEqual(decode_record(RECORD).status, "synced")
        self.assertEqual(decode_record({**RECORD, "syncedLyrics": None}).status, "unsynced")
        self.assertEqual(decode_record({"instrumental": True}).status, "instrumental")
        self.assertEqual(decode_record(None).status, "missing")
        self.assertEqual(decode_record({"syncedLyrics": "malformed"}).status, "missing")

    def test_metadata_signature_does_not_depend_on_spotify_id(self):
        self.assertEqual(signature(TRACK), signature(replace(TRACK, id="test:2")))
        self.assertNotEqual(signature(TRACK), signature(replace(TRACK, duration_seconds=200)))

    def test_retry_after_handles_bad_numbers_and_http_dates(self):
        self.assertEqual(retry_delay("12"), 12)
        self.assertEqual(retry_delay("NaN"), 5)
        self.assertEqual(retry_delay("nonsense"), 5)
        self.assertEqual(retry_delay("Wed, 01 Jan 2020 00:00:00 GMT"), 0)


class RepositoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.cache = LyricsCache(Path(self.temp.name) / "lyrics.sqlite3")
        self.repositories = []

    async def asyncTearDown(self):
        for repository in self.repositories:
            await repository.close()
        self.temp.cleanup()

    def repo(self, handler, **kwargs):
        client = httpx.AsyncClient(base_url="https://lrclib.net", transport=httpx.MockTransport(handler))
        repository = LyricsRepository(self.cache, "test@example.com", client=client, **kwargs)
        self.repositories.append(repository)
        return repository

    async def test_lookup_caches_success_and_identifies_only_to_lrclib(self):
        requests = []
        def handler(request):
            requests.append(request)
            return httpx.Response(200, json=RECORD)
        repository = self.repo(handler)
        result = await repository.lookup(TRACK)
        self.assertEqual(result.status, "synced")
        cached = await repository.lookup(TRACK)
        self.assertEqual(cached.source, "cache")
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].url.host, "lrclib.net")
        self.assertIn("Lyricode/", requests[0].headers["User-Agent"])
        self.assertIn("test@example.com", requests[0].headers["User-Agent"])
        self.assertEqual(float(requests[0].url.params["duration"]), 120)

    async def test_missing_lyrics_searches_only_lrclib_and_negative_caches(self):
        paths = []
        def handler(request):
            paths.append(request.url.path)
            return httpx.Response(404) if request.url.path == "/api/get" else httpx.Response(200, json=[])
        repository = self.repo(handler)
        self.assertEqual((await repository.lookup(TRACK)).status, "missing")
        self.assertEqual((await repository.lookup(TRACK)).source, "cache")
        self.assertEqual(paths, ["/api/get", "/api/search"])

    async def test_offline_mode_never_contacts_network(self):
        def handler(request):
            self.fail("Offline mode made a request")
        repository = self.repo(handler, offline=True)
        self.assertEqual((await repository.lookup(TRACK)).status, "missing")
        self.cache.put(signature(TRACK), RECORD)
        self.assertEqual((await repository.lookup(TRACK)).source, "offline cache")

    async def test_rate_limit_honours_retry_after_across_tracks(self):
        requests = []
        def handler(request):
            requests.append(request)
            return httpx.Response(429, headers={"Retry-After": "120"}, text="edge rejection")
        repository = self.repo(handler)
        first = await repository.lookup(TRACK)
        self.assertEqual(first.status, "error")
        self.assertGreaterEqual(first.retry_after, 120)
        second = await repository.lookup(replace(TRACK, id="other", title="Other song"))
        self.assertEqual(second.status, "error")
        self.assertEqual(len(requests), 1)
        self.assertIsNone(self.cache.get(signature(TRACK)))

    async def test_offline_stale_cache_fallback_does_not_lose_lyrics(self):
        self.cache.put(signature(TRACK), RECORD)
        with sqlite3.connect(self.cache.path) as connection:
            connection.execute("UPDATE lyrics_v1 SET expires = ?", (time.time() - 10,))
        def handler(request):
            raise httpx.ConnectError("offline", request=request)
        result = await self.repo(handler).lookup(TRACK)
        self.assertEqual(result.status, "synced")
        self.assertEqual(result.source, "offline cache")
        self.assertIsNotNone(result.retry_after)

    async def test_corrupt_cache_is_nonfatal(self):
        self.cache.path.write_text("not a sqlite database")
        result = await self.repo(lambda request: httpx.Response(200, json=RECORD)).lookup(TRACK)
        self.assertEqual(result.status, "synced")
        self.assertIn("cache unavailable", result.message)

    async def test_malformed_http_response_is_not_cached_as_missing(self):
        for response in (httpx.Response(200, text="not json"), httpx.Response(500), httpx.Response(200, content=b"{", headers={"Content-Type": "application/json"})):
            result = await self.repo(lambda request: response).lookup(TRACK)
            self.assertEqual(result.status, "error")
            self.assertIsNone(self.cache.get(signature(TRACK)))

    async def test_search_fallback_rejects_wrong_duration(self):
        def handler(request):
            return httpx.Response(404) if request.url.path == "/api/get" else httpx.Response(200, json=[{**RECORD, "duration": 200}])
        self.assertEqual((await self.repo(handler).lookup(TRACK)).status, "missing")

    async def test_requests_are_serial_even_across_concurrent_lookups(self):
        active = maximum = 0
        async def handler(request):
            nonlocal active, maximum
            active += 1
            maximum = max(maximum, active)
            await asyncio.sleep(0.03)
            active -= 1
            return httpx.Response(200, json=RECORD)
        repository = self.repo(handler)
        await asyncio.gather(repository.lookup(TRACK), repository.lookup(TRACK, refresh=True))
        self.assertEqual(maximum, 1)
