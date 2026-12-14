"""Pure lyrical syntax rules with a character-level map back to the lyrics."""

from dataclasses import dataclass
from random import Random
import re


STYLES = ("flow", "minimal", "cascade", "object", "functional", "hybrid")
WORD = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*['’]?", re.UNICODE)


@dataclass(frozen=True)
class FormatOptions:
    style: str = "flow"
    indent_width: int = 4
    joiner: str = "."
    semicolons: bool = True
    phrase_min_words: int = 5
    block_connectors: tuple[str, ...] = ("when", "if", "while", "unless", "until", "because")
    phrase_starters: tuple[str, ...] = ("you're", "you’re", "all", "there", "where", "that", "inside", "without")
    block_body_lines: int = 2
    functional_leads: tuple[str, ...] = ("and", "but", "so", "yeah", "oh", "hey")
    call_verbs: tuple[str, ...] = ("is", "are", "was", "were", "love", "want", "need", "feel", "find", "found", "know", "believe", "leave", "bring", "keep", "hold", "seek")
    continuation_endings: tuple[str, ...] = ("to see", "to believe", "to know")

    def __post_init__(self):
        if self.style not in STYLES:
            raise ValueError(f"Unknown syntax style: {self.style}")
        if not 0 <= self.indent_width <= 8:
            raise ValueError("indent_width must be between 0 and 8")
        if self.joiner not in (".", " ", "::", "_"):
            raise ValueError("joiner must be '.', ' ', '::' or '_'")
        if not 2 <= self.phrase_min_words <= 30:
            raise ValueError("phrase_min_words must be between 2 and 30")
        if not 1 <= self.block_body_lines <= 8:
            raise ValueError("block_body_lines must be between 1 and 8")


@dataclass(frozen=True)
class CodeChar:
    char: str
    lyric_line: int
    source_offset: int
    inserted: bool


@dataclass(frozen=True)
class CodeDocument:
    text: str
    mapping: tuple[CodeChar, ...]


def lexical_words(text: str) -> list[str]:
    return WORD.findall(text)


def format_lyrics(
    lines: list[str] | tuple[str, ...],
    options: FormatOptions = FormatOptions(),
    *,
    variation_seed: int | None = None,
) -> CodeDocument:
    """Only insert syntax and normalise whitespace; preserve original punctuation."""
    if options.style in ("object", "functional", "hybrid"):
        return _format_expressive(lines, options, variation_seed)
    output: list[CodeChar] = []
    indent = " " * options.indent_width
    pending_block = False

    for index, line in enumerate(lines):
        tokens = list(re.finditer(r"\S+", line))
        if not tokens:
            # Timed blank lines express instrumental gaps, not lyrical words.
            continue

        def syntax(text: str, anchor: int):
            output.extend(CodeChar(char, index, anchor, True) for char in text)

        def original(token):
            output.extend(CodeChar(char, index, token.start() + offset, False) for offset, char in enumerate(token.group()))

        def phrase(parts):
            for n, token in enumerate(parts):
                if n:
                    syntax(options.joiner, token.start())
                original(token)

        first = tokens[0].start()
        last = tokens[-1].end() - 1
        if output:
            syntax("\n" if pending_block else "\n\n", first)
        if pending_block:
            syntax(indent, first)

        first_word = lexical_words(tokens[0].group())
        connector = first_word[0].casefold() if first_word else ""
        has_following = any(text.strip() for text in lines[index + 1:])
        opens_block = (
            options.style == "flow" and not pending_block and has_following
            and connector in options.block_connectors and len(tokens) > 1
        )
        if opens_block:
            original(tokens[0])
            syntax(" (", tokens[1].start())
            phrase(tokens[1:])
            syntax(") {", last)
            pending_block = True
            continue

        if options.style == "cascade" and len(tokens) >= options.phrase_min_words:
            # Clause punctuation takes precedence over an even phrase split.
            split = next((n + 1 for n, token in enumerate(tokens[:-1]) if token.group().endswith((",", ":", "—"))), len(tokens) // 2)
            phrase(tokens[:split])
            syntax("\n" + indent + "=> ", tokens[split].start())
            phrase(tokens[split:])
        elif options.style == "flow" and len(tokens) >= options.phrase_min_words:
            split = next((n for n in range(2, len(tokens) - 1) if tokens[n].group().casefold().strip(",.!?\"") in options.phrase_starters), len(tokens) // 2)
            phrase(tokens[:split])
            syntax("(", tokens[split].start())
            phrase(tokens[split:])
            syntax(")", last)
        else:
            phrase(tokens)
        if options.semicolons:
            syntax(";", last)
        if pending_block:
            syntax("\n}", last)
            pending_block = False

    return _finish(output, lines)


def _finish(output: list[CodeChar], lines: list[str] | tuple[str, ...]) -> CodeDocument:
    document = CodeDocument("".join(item.char for item in output), tuple(output))
    # This also protects punctuation, contractions and non-Latin text, independently
    # of the word tokenizer used for highlighting.
    recovered = "".join(item.char for item in output if not item.inserted)
    expected = "".join(char for line in lines for char in line if not char.isspace())
    if recovered != expected:
        raise ValueError("A formatting rule changed the source lyrics")
    return document


def _word(token: re.Match) -> str:
    words = lexical_words(token.group())
    return words[0].casefold().replace("’", "'") if words else ""


_SUBJECTS = {"i", "you", "we", "he", "she", "they", "i'm", "you're", "we're", "he's", "she's", "they're", "i've", "you've", "we've", "they've"}
_OBJECTS = {"it", "you", "me", "us", "them", "this", "that"}
_PHRASE_STARTS = {"in", "on", "at", "with", "from", "for", "into", "under", "over", "beside", "before", "after"}
_CLAUSE_BREAKS = (",", ":", ";", "—", "–")
_BLOCK_LEADS = (("every", "time"), ("each", "time"), ("as", "long", "as"), ("even", "if"), ("whenever",))
_HYBRID_LAYOUTS = ("object", "functional", "cascade", "hybrid")


def _call_split(tokens: list[re.Match], options: FormatOptions) -> int | None:
    # A new subject starts a clause: and.darling(you're...). Otherwise use a
    # familiar predicate: your.heart.is(...) or and.I.found(...).
    for index in range(1, len(tokens) - 1):
        if _word(tokens[index]) in options.call_verbs and _word(tokens[index - 1]) != "to":
            # "love is ..." uses love as a subject, rather than a call verb.
            following = _word(tokens[index + 1])
            if following in ("is", "are", "was", "were") and following in options.call_verbs:
                continue
            return index + 1
        if index >= 2 and _word(tokens[index]) in _SUBJECTS:
            return index
    return None


def _phrase_split(tokens: list[re.Match], options: FormatOptions) -> int:
    for index in range(1, len(tokens)):
        if tokens[index - 1].group().endswith(_CLAUSE_BREAKS):
            return index
    for index in range(2, len(tokens) - 1):
        word = _word(tokens[index])
        if word in _PHRASE_STARTS or word in options.phrase_starters:
            return index
    return max(1, len(tokens) // 2)


def _format_expressive(
    lines: list[str] | tuple[str, ...], options: FormatOptions, variation_seed: int | None,
) -> CodeDocument:
    """Screenshot-inspired dotted calls, multi-line blocks and arrow chains."""
    output: list[CodeChar] = []
    layout = options.style
    rng = None
    if layout == "hybrid":
        rng = Random(repr(tuple(lines)) if variation_seed is None else variation_seed)
        layout = ""
    indent = " " * options.indent_width
    remaining = 0
    continuation = False
    token_lines = [list(re.finditer(r"\S+", line)) for line in lines]
    words = [tuple(word.casefold().replace("’", "'") for word in lexical_words(line)) for line in lines]
    endings = [tuple(ending.casefold().split()) for ending in options.continuation_endings if ending.strip()]

    def block_head(tokens: list[re.Match]) -> int:
        prefix = tuple(_word(token) for token in tokens[:3])
        for lead in _BLOCK_LEADS:
            if len(tokens) > len(lead) and prefix[:len(lead)] == lead:
                return len(lead)
        return int(len(tokens) > 1 and prefix[0] in options.block_connectors)

    def starts_repeat(index: int) -> bool:
        return bool(index + 1 < len(lines) and words[index] and words[index] == words[index + 1])

    def body_length(index: int, repeating: bool) -> int:
        end = min(len(lines), index + 1 + options.block_body_lines)
        count = 0
        for following in range(index + 1, end):
            tokens = token_lines[following]
            if not tokens:
                break
            if repeating:
                if words[following] != words[index]:
                    break
            elif block_head(tokens) or starts_repeat(following):
                break
            count += 1
        return count

    for index, tokens in enumerate(token_lines):
        if not tokens:
            continue

        # Pick once per group so its body and closing syntax agree. Rebuilding
        # with the same seed gives the playback timeline the same character map.
        if rng is not None and not (remaining or continuation):
            layout = rng.choice([choice for choice in _HYBRID_LAYOUTS if choice != layout])
        arrows = layout != "object"
        braces = layout in ("object", "hybrid")
        cascades = layout in ("cascade", "hybrid")

        def syntax(text: str, anchor: int):
            output.extend(CodeChar(char, index, anchor, True) for char in text)

        def original(token):
            output.extend(CodeChar(char, index, token.start() + offset, False) for offset, char in enumerate(token.group()))

        def phrase(parts):
            for number, token in enumerate(parts):
                if number:
                    previous = parts[number - 1].group()
                    separator = " " if previous.endswith(_CLAUSE_BREAKS + ("!", "?", ".", "…")) else options.joiner
                    syntax(separator, token.start())
                original(token)

        def cascade(parts, extra_indent: str):
            if not cascades or len(parts) < options.phrase_min_words:
                phrase(parts)
                return
            split = _phrase_split(parts, options)
            phrase(parts[:split])
            syntax("\n" + extra_indent + "=> ", parts[split].start())
            phrase(parts[split:])

        def call(split: int, *, end: int | None = None, comma_argument: bool = False):
            phrase(tokens[:split])
            opening = " (" if tokens[split - 1].group().endswith(_CLAUSE_BREAKS) else "("
            syntax(opening, tokens[split].start())
            arguments = tokens[split:end]
            if comma_argument and len(arguments) > 1 and _word(arguments[0]) in _OBJECTS:
                original(arguments[0])
                separator = " " if arguments[0].group().endswith(_CLAUSE_BREAKS) else ", "
                syntax(separator, arguments[1].start())
                phrase(arguments[1:])
            else:
                phrase(arguments)
            syntax(")", arguments[-1].end() - 1)

        first, last = tokens[0].start(), tokens[-1].end() - 1
        in_body = remaining > 0
        if output:
            syntax("\n" if in_body or continuation else "\n\n", first)

        if in_body:
            syntax(indent + ("=> " if arrows else ""), first)
            cascade(tokens, indent * 2)
            remaining -= 1
            if options.semicolons and (braces or remaining == 0) and not tokens[-1].group().endswith(";"):
                syntax(";", last)
            if braces and remaining == 0:
                syntax("\n}", last)
            continue

        if continuation:
            syntax(indent + "=> ", first)
            cascade(tokens, indent * 2)
            if options.semicolons and not tokens[-1].group().endswith(";"):
                syntax(";", last)
            continuation = False
            continue

        repeating = starts_repeat(index)
        head = block_head(tokens)
        if repeating or head:
            remaining = body_length(index, repeating)
            if len(tokens) > 1:
                call(head or _phrase_split(tokens, options))
            else:
                phrase(tokens)
            if repeating:
                syntax(" ↻", last)
        elif arrows and index + 1 < len(lines) and token_lines[index + 1] and any(
            words[index][-len(ending):] == ending for ending in endings
        ) and not starts_repeat(index + 1) and not block_head(token_lines[index + 1]):
            phrase(tokens)
            continuation = True
        elif arrows and len(tokens) >= 4 and _word(tokens[0]) in options.functional_leads and _word(tokens[1]) not in _SUBJECTS:
            original(tokens[0])
            syntax("(", tokens[1].start())
            original(tokens[1])
            syntax(")\n" + indent + "=> " if cascades else ") => ", tokens[2].start())
            cascade(tokens[2:], indent * 2)
        else:
            split = _call_split(tokens, options) if len(tokens) >= options.phrase_min_words else None
            if split is not None and cascades and len(tokens) - split >= 3:
                end = split + _phrase_split(tokens[split:], options)
                call(split, end=end, comma_argument=arrows)
                syntax("\n" + indent + "=> ", tokens[end].start())
                phrase(tokens[end:])
            elif split is not None:
                call(split, comma_argument=arrows)
            elif len(tokens) >= min(3, options.phrase_min_words):
                split = _phrase_split(tokens, options)
                remaining = body_length(index, False)
                if rng is not None and remaining > 1:
                    remaining = rng.randint(1, remaining)
                if arrows and not remaining:
                    phrase(tokens[:split])
                    syntax("\n" + indent + "=> ", tokens[split].start())
                    phrase(tokens[split:])
                else:
                    call(split)
            else:
                phrase(tokens)
        if remaining and braces:
            syntax(" {", last)
        elif options.semicolons and not (remaining or continuation) and not tokens[-1].group().endswith(";"):
            syntax(";", last)

    return _finish(output, lines)
