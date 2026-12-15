"""Validated TOML settings; private contact details stay outside source files."""

from dataclasses import asdict, dataclass, field
import json
import math
import os
from pathlib import Path
import re
import tempfile
import tomllib
from urllib.parse import urlparse

from .formatting import FormatOptions
from .i18n import LANGUAGES


THEME_NAMES = ("midnight", "ember", "phosphor")
WINDOW_CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")


def valid_contact(value: str) -> bool:
    if not value or any(char.isspace() or ord(char) < 32 for char in value):
        return False
    url = urlparse(value)
    return bool((url.scheme in ("https", "http") and url.netloc) or re.fullmatch(r"[^@<>\s]+@[^@<>\s]+\.[^@<>\s]+", value))


def default_config_path() -> Path:
    if os.environ.get("LYRICODE_CONFIG"):
        return Path(os.environ["LYRICODE_CONFIG"]).expanduser()
    local = Path.cwd() / "lyricode.local.toml"
    if local.is_file():
        return local
    return Path.home() / "Library/Application Support/lyricode/config.toml"


@dataclass
class Settings:
    contact: str = ""
    theme: str = "midnight"
    offset: float = 0.0
    poll_interval: float = 0.5
    cache_path: str = "~/Library/Caches/lyricode/lyrics.sqlite3"
    offline: bool = False
    formatting: FormatOptions = field(default_factory=FormatOptions)
    window_corner: str = "bottom-right"
    window_width: int = 720
    window_height: int = 480
    language: str = "en"

    def validate(self):
        if self.contact and not valid_contact(self.contact):
            raise ValueError("contact must be an email address or project URL")
        if self.theme not in THEME_NAMES:
            raise ValueError(f"theme must be one of {', '.join(THEME_NAMES)}")
        if not math.isfinite(self.offset) or not -30 <= self.offset <= 30:
            raise ValueError("offset must be between -30 and +30 seconds")
        if not math.isfinite(self.poll_interval) or not 0.1 <= self.poll_interval <= 10:
            raise ValueError("poll_interval must be between 0.1 and 10 seconds")
        if not isinstance(self.offline, bool):
            raise ValueError("offline must be true or false")
        if not isinstance(self.cache_path, str) or not self.cache_path:
            raise ValueError("cache_path must be a nonempty path")
        if self.window_corner not in WINDOW_CORNERS:
            raise ValueError(f"window_corner must be one of {', '.join(WINDOW_CORNERS)}")
        if self.language not in LANGUAGES:
            raise ValueError(f"language must be one of {', '.join(LANGUAGES)}")
        for name in ("window_width", "window_height"):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(f"{name} must be a positive whole number in macOS points")
        return self


def load_settings(path: Path) -> Settings:
    if not path.exists():
        return Settings()
    with path.open("rb") as stream:
        data = tomllib.load(stream)
    allowed = set(Settings.__dataclass_fields__)
    if set(data) - allowed:
        raise ValueError(f"Unknown settings: {', '.join(sorted(set(data) - allowed))}")
    options = data.pop("formatting", {})
    for key in ("block_connectors", "phrase_starters", "functional_leads", "call_verbs", "continuation_endings"):
        if key in options:
            options[key] = tuple(options[key])
    data["formatting"] = FormatOptions(**options)
    return Settings(**data).validate()


def save_settings(path: Path, settings: Settings):
    """Atomic, owner-readable settings file. A failure never truncates old settings."""
    settings.validate()
    data = asdict(settings)
    formatting = data.pop("formatting")

    def literal(value):
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, (list, tuple)):
            return "[" + ", ".join(literal(item) for item in value) + "]"
        return json.dumps(value, ensure_ascii=False)

    content = "# Private local preferences. Contact is sent only to LRCLIB.\n"
    content += "\n".join(f"{key} = {literal(value)}" for key, value in data.items())
    content += "\n\n[formatting]\n"
    content += "\n".join(f"{key} = {literal(value)}" for key, value in formatting.items()) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".lyricode-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write(content)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
