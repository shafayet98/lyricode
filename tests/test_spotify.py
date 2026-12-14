import asyncio
import json
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from lyricode.cli import main
from lyricode.models import PlaybackState
from lyricode.spotify import SpotifyClient, SpotifyError, _script_error, parse_snapshot


def payload(state="playing", position=12.75, track_id="spotify:track:example"):
    return json.dumps({
        "state": state,
        "position_seconds": position,
        "track": {
            "id": track_id, "title": 'A "quoted" song\nwith Unicode 愛',
            "artist": "An artist", "album": "An album", "duration_seconds": 245.123,
        },
    })


class SnapshotTests(unittest.TestCase):
    def test_preserves_metadata_and_fractional_seconds(self):
        snapshot = parse_snapshot(payload(), 10, 10.2)
        self.assertEqual(snapshot.state, PlaybackState.PLAYING)
        self.assertEqual(snapshot.track.title, 'A "quoted" song\nwith Unicode 愛')
        self.assertEqual(snapshot.track.duration_seconds, 245.123)
        self.assertEqual(snapshot.position_seconds, 12.75)
        self.assertAlmostEqual(snapshot.observed_at_monotonic, 10.1)
        self.assertAlmostEqual(snapshot.read_latency_seconds, 0.2)
        self.assertEqual(json.loads(json.dumps(snapshot.to_dict()))["state"], "playing")

    def test_closed_and_stopped_without_track(self):
        for state in ("not_running", "stopped"):
            snapshot = parse_snapshot(json.dumps({"state": state, "position_seconds": 0, "track": None}), 0, 1)
            self.assertIsNone(snapshot.track)

    def test_snapshots_reflect_pause_resume_seeks_repeat_and_skip(self):
        cases = [
            ("playing", 100, "a"), ("paused", 100, "a"),
            ("playing", 100, "a"), ("playing", 170, "a"),
            ("playing", 20, "a"), ("playing", 0, "a"), ("playing", 0, "b"),
        ]
        for state, position, track_id in cases:
            snapshot = parse_snapshot(payload(state, position, track_id), 0, 1)
            self.assertEqual((snapshot.state.value, snapshot.position_seconds, snapshot.track.id), (state, position, track_id))

    def test_clamps_position_at_duration(self):
        self.assertEqual(parse_snapshot(payload(position=999), 0, 1).position_seconds, 245.123)

    def test_rejects_corrupt_or_inconsistent_bridge_output(self):
        invalid = ["", "null", "[]", "{}", "not json"]
        original = json.loads(payload())
        for position in (-1, "12.0", float("nan"), float("inf"), True):
            invalid.append(json.dumps({**original, "position_seconds": position}))
        invalid.extend([
            json.dumps({**original, "state": "unknown"}),
            json.dumps({**original, "state": "not_running"}),
            json.dumps({**original, "track": None}),
            json.dumps({**original, "track": {**original["track"], "id": ""}}),
        ])
        for raw in invalid:
            with self.subTest(raw=raw), self.assertRaises(SpotifyError) as caught:
                parse_snapshot(raw, 0, 1)
            self.assertEqual(caught.exception.code, "invalid_response")

    def test_localised_automation_errors_use_numeric_codes(self):
        self.assertEqual(_script_error("Une erreur (-1743)").code, "permission_denied")
        self.assertEqual(_script_error("Changed (-2701)").code, "temporarily_unavailable")
        self.assertEqual(_script_error("Timeout (-1712)").code, "timeout")
        self.assertEqual(_script_error("Unexpected (-1)").code, "applescript_error")

    def test_cli_rejects_invalid_intervals(self):
        for value in ("nan", "inf", "0", "-1"):
            with self.subTest(value=value), patch("sys.stderr"), self.assertRaises(SystemExit) as caught:
                main(["--interval", value])
            self.assertEqual(caught.exception.code, 2)

    def test_script_escapes_application_path(self):
        with patch("lyricode.spotify.sys.platform", "darwin"), patch.object(Path, "is_dir", return_value=True):
            script = SpotifyClient(app_path=Path('/Applications/A "special" Spotify.app'))._script()
        self.assertIn(r'A \"special\" Spotify.app', script)
        self.assertNotIn("__SPOTIFY_APP__", script)


class ClientTests(unittest.IsolatedAsyncioTestCase):
    def client(self, timeout=1):
        client = SpotifyClient(timeout=timeout)
        client._script = lambda: "a read-only script"
        return client

    async def test_reads_without_shell_interpolation(self):
        process = MagicMock()
        process.communicate = AsyncMock()
        process.returncode = 0
        process.communicate.return_value = (payload().encode(), b"")
        with patch("asyncio.create_subprocess_exec", return_value=process) as spawn:
            snapshot = await self.client().read()
        self.assertEqual(snapshot.track.id, "spotify:track:example")
        self.assertEqual(spawn.call_args.args, ("/usr/bin/osascript", "-"))
        process.communicate.assert_awaited_once_with(b"a read-only script")

    async def test_permission_error_is_actionable(self):
        process = MagicMock()
        process.communicate = AsyncMock()
        process.returncode = 1
        process.communicate.return_value = (b"", b"Not authorised (-1743)")
        with patch("asyncio.create_subprocess_exec", return_value=process), self.assertRaises(SpotifyError) as caught:
            await self.client().read()
        self.assertEqual(caught.exception.code, "permission_denied")
        self.assertIn("Automation", str(caught.exception))

    async def test_timeout_kills_and_reaps_child(self):
        process = MagicMock()
        process.communicate = AsyncMock()
        process.returncode = None

        async def communicate(data=None):
            if data is not None:
                await asyncio.sleep(10)
            return b"", b""

        process.communicate.side_effect = communicate
        with patch("asyncio.create_subprocess_exec", return_value=process), self.assertRaises(SpotifyError) as caught:
            await self.client(timeout=0.01).read()
        self.assertEqual(caught.exception.code, "timeout")
        process.kill.assert_called_once()
        self.assertEqual(process.communicate.await_count, 2)

    async def test_cancellation_kills_and_reaps_child(self):
        process = MagicMock()
        process.communicate = AsyncMock()
        process.returncode = None
        entered = asyncio.Event()

        async def communicate(data=None):
            if data is not None:
                entered.set()
                await asyncio.sleep(10)
            return b"", b""

        process.communicate.side_effect = communicate
        with patch("asyncio.create_subprocess_exec", return_value=process):
            task = asyncio.create_task(self.client().read())
            await entered.wait()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        process.kill.assert_called_once()
        self.assertEqual(process.communicate.await_count, 2)

    async def test_watch_recovers_after_error(self):
        client = self.client()
        snapshot = parse_snapshot(payload(), 0, 1)
        client.read = AsyncMock(side_effect=[SpotifyError("timeout", "try again"), snapshot])
        events = client.watch(0.1)
        self.assertIsInstance(await anext(events), SpotifyError)
        self.assertIs(await anext(events), snapshot)
        await events.aclose()

    async def test_no_overlap_when_reads_are_slow(self):
        client = self.client()
        active = 0
        maximum = 0

        async def slow_read():
            nonlocal active, maximum
            active += 1
            maximum = max(maximum, active)
            await asyncio.sleep(0.12)
            active -= 1
            return parse_snapshot(payload(), 0, 1)

        client.read = slow_read
        events = client.watch(0.1)
        await anext(events)
        await anext(events)
        await events.aclose()
        self.assertEqual(maximum, 1)


if __name__ == "__main__":
    unittest.main()
