"""Install a macOS login agent that opens lyrics on Spotify playback."""

from contextlib import contextmanager
import fcntl
from importlib.resources import files
import os
from pathlib import Path
import plistlib
import shlex
import subprocess
import sys
from tempfile import NamedTemporaryFile
import time

from .config import Settings


LABEL = "com.lyricode.spotify-autolaunch"


def _support_dir() -> Path:
    return Path.home() / "Library/Application Support/lyricode"


def _install_file(path: Path, data: bytes, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        pending = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            pending.chmod(mode)
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def _launchctl(*args: str, check: bool = True) -> bool:
    result = subprocess.run(["/bin/launchctl", *args], capture_output=True, text=True)
    if check and result.returncode:
        raise OSError(result.stderr.strip() or f"launchctl {args[0]} failed ({result.returncode})")
    return result.returncode == 0


def configure(action: str, config_path: Path) -> None:
    if sys.platform != "darwin":
        raise ValueError("Automatic launch requires macOS.")

    domain = f"gui/{os.getuid()}"
    service = f"{domain}/{LABEL}"
    loaded = _launchctl("print", service, check=False)
    plist = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
    if action == "status":
        print("Spotify auto-launch is running." if loaded else "Spotify auto-launch is off.")
        return

    support = _support_dir()
    launcher = support / "Lyricode.command"
    watcher = support / "spotify-watch.js"
    if action == "disable":
        if loaded:
            _launchctl("bootout", service)
        plist.unlink(missing_ok=True)
        launcher.unlink(missing_ok=True)
        watcher.unlink(missing_ok=True)
        print("Spotify auto-launch disabled.")
        return

    command = shlex.join([sys.executable, "-m", "lyricode", "--spotify-popup", "--config", str(config_path)])
    _install_file(launcher, f"#!/bin/zsh\ncd -- {shlex.quote(str(Path.cwd()))} || exit 1\nexec {command}\n".encode(), 0o700)
    watcher_data = files("lyricode").joinpath("spotify-watch.js").read_bytes()
    plist_data = plistlib.dumps({
        "Label": LABEL,
        "ProgramArguments": ["/usr/bin/osascript", "-l", "JavaScript", str(watcher), str(launcher), str(support / "spotify-window.lock")],
        "KeepAlive": True,
        "LimitLoadToSessionType": "Aqua",
        "StandardErrorPath": str(support / "spotify-watch.log"),
    })
    if (
        loaded
        and watcher.is_file() and watcher.read_bytes() == watcher_data
        and plist.is_file() and plist.read_bytes() == plist_data
    ):
        print("Spotify auto-launch updated. The next lyrics window will use your settings.")
        return

    if loaded:
        _launchctl("bootout", service)
        deadline = time.monotonic() + 5
        while _launchctl("print", service, check=False):
            if time.monotonic() >= deadline:
                raise OSError("The Spotify launch agent did not stop in time.")
            time.sleep(0.05)
    _install_file(watcher, watcher_data)
    _install_file(plist, plist_data)
    try:
        _launchctl("bootstrap", domain, str(plist))
    except OSError:
        plist.unlink(missing_ok=True)
        raise
    print("Spotify auto-launch enabled. Start or resume playback in Spotify to open lyrics.")


def position_window(settings: Settings) -> None:
    if not sys.stdout.isatty():
        return
    try:
        tty = os.ttyname(sys.stdout.fileno())
        script = files("lyricode").joinpath("position-window.applescript").read_bytes()
        subprocess.run(
            ["/usr/bin/osascript", "-", tty, settings.window_corner, str(settings.window_width), str(settings.window_height)],
            input=script, stdout=subprocess.DEVNULL, check=True, timeout=3,
        )
    except (OSError, subprocess.SubprocessError):
        print("Lyricode could not position its Terminal window.", file=sys.stderr)


@contextmanager
def spotify_window():
    """Let the login agent detect an existing Spotify lyrics session."""
    try:
        directory = _support_dir()
        directory.mkdir(parents=True, exist_ok=True)
        lock = os.open(directory / "spotify-window.lock", os.O_RDONLY | os.O_CREAT, 0o600)
    except OSError:
        yield
        return
    try:
        fcntl.flock(lock, fcntl.LOCK_SH)
        yield
    finally:
        os.close(lock)
