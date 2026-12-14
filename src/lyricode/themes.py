"""Editor palettes and safe Rich span highlighting (never lyric markup)."""

from dataclasses import dataclass
import re

from rich.text import Text

from .formatting import WORD


@dataclass(frozen=True)
class Palette:
    background: str
    surface: str
    foreground: str
    muted: str
    active: str
    accent: str
    pronoun: str
    emotion: str
    connector: str
    operator: str


PALETTES = {
    "midnight": Palette("#0c0e14", "#141923", "#d7dce5", "#69758c", "#1b2535", "#8ab4f8", "#c4a7e7", "#ed8796", "#8bd5ca", "#8194b8"),
    "ember": Palette("#171210", "#231b17", "#ebdbc9", "#a28c7d", "#35271f", "#f2b77c", "#d5abde", "#ed8d8d", "#c3ce8a", "#c5a88f"),
    "phosphor": Palette("#0b1411", "#12221b", "#d1e4d4", "#749b85", "#1b3328", "#a6e3a1", "#9ed3c4", "#e5c890", "#b5dba3", "#7cab92"),
}

PRONOUNS = {"i", "me", "my", "mine", "you", "your", "yours", "we", "us", "our", "ours", "he", "she", "it", "they", "them", "their"}
EMOTIONS = {"love", "heart", "soul", "heaven", "dream", "dreams", "hope", "fear", "afraid", "lonely", "alone", "pain", "hurt", "cry", "tears", "happy", "sad", "miss", "want", "need", "forever", "believe", "feel", "light", "home"}
CONNECTORS = {"and", "but", "or", "when", "if", "while", "because", "so", "then", "though", "although", "unless", "until", "yet"}
OPERATORS = re.compile(r"=>|::|[.(){}\[\],;_=↻]")


def highlight_line(text: str, palette: Palette) -> Text:
    result = Text(text, style=palette.foreground, no_wrap=True)
    for match in OPERATORS.finditer(text):
        result.stylize(palette.operator, match.start(), match.end())
    for match in WORD.finditer(text):
        word = match.group().casefold().replace("’", "'")
        root = word.split("'")[0]
        if root in PRONOUNS:
            result.stylize(palette.pronoun, match.start(), match.end())
        elif word in EMOTIONS:
            result.stylize(palette.emotion, match.start(), match.end())
        elif word in CONNECTORS:
            result.stylize(palette.connector, match.start(), match.end())
    return result
