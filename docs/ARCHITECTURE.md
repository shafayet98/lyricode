# Architecture

The initial project folder was empty. All six prototype phases are integrated;
the user authorised completing the remaining phases together after Phase 1.

```text
Spotify desktop → asynchronous AppleScript → immutable playback snapshot
                                              │                 │
                                        track signature    monotonic clock
                                              ↓                 │
                                   SQLite cache / LRCLIB          │
                                              ↓                 │
                                      timestamped lines          │
                                              ↓                 │
                                formatting + source mapping      │
                                              ↓                 ↓
                                   character reveal timeline ← position
                                              ↓
                                 Textual viewport + Rich spans
```

## Modules

| Module | Responsibility |
| --- | --- |
| `models.py` | Immutable track/playback data; seconds throughout Python |
| `playback.applescript` | Read-only Spotify transaction; Foundation JSON |
| `spotify.py` | Async subprocess lifetime, timeouts, validation and polling |
| `lyrics.py` | LRC parsing, recording matching, LRCLIB requests and SQLite |
| `formatting.py` | Pure configurable rules and source-preserving character map |
| `sync.py` | Playback clock, estimated word timings and reveal timeline |
| `themes.py` | Rich span highlighting and three independent palettes |
| `app.py` | Textual viewport, async orchestration, controls and dialogs |
| `config.py` | Validated TOML settings and atomic private preferences writes |
| `demo.py` | Original offline fixture and controllable demo playback |
| `cli.py` | Editor launch, demo, preview and playback diagnostics |

## Playback

Resolve Spotify's installed application path explicitly; name/bundle lookup
failed in the initial execution environment. Check `running` before reading
properties so Spotify is not launched. Read metadata and confirm ID/state still
match, reducing transition races without claiming fully atomic reads.

Spotify returns duration in milliseconds despite the installed dictionary's
description; divide by 1,000. Position is already in seconds. A snapshot carries
the midpoint of monotonic request start/end and its read latency. This is an
observation estimate, not audio sample timing.

The clock interpolates playing snapshots, freezes paused ones and bounds
extrapolation from stale observations. Integration errors freeze the last
displayed position until a valid snapshot. Reveal count always derives from
position, so seeks/repeats need no fragile incremental typing state. Track
identity also includes the metadata signature.

## LRCLIB and caching

Only `https://lrclib.net/api/get` and `/api/search` are used. Requests have an
identified User-Agent, timeouts, no redirects and no environment proxy discovery.
An async lock serialises requests and enforces cooldown, including 429/503
`Retry-After` with jitter. Failures retain a retry delay instead of blocking the
UI or populating the negative cache.

Match title/artist conservatively and require duration within two seconds.
Prefer the same album among search matches; reject differing ambiguous versions.
SQLite stores raw provider records by normalised metadata signature, with 30-day
positive expiry and one-day missing expiry. Expired lyrics remain usable offline
or after network failure. Database work runs in worker threads with short-lived
connections. Cache errors are nonfatal.

Textual workers cancel earlier lookups on a track change; a generation check
also rejects late results if cancellation is ignored. Retries are independent
of playback and animation. No HTTP work occurs in the 30 Hz animation callback.
Missing, instrumental, unsynced and temporary-error states remain distinct.

The parser expands repeated LRC timestamps, honours offset metadata, sorts
stably and retains timed blanks. Enhanced LRC markers are removed from display;
their word timings are currently not used. Lyricsfile YAML word timings are not
consumed. Word timing is explicitly labelled estimated, as allowed by the
line-level timing requirement.

## Formatting and reveal

Rules insert syntax and normalise whitespace while preserving every original
non-whitespace character. They never change case, expand contractions, remove
punctuation or deduplicate phrases. Each original character maps to its source
line/offset; inserted characters map to neighbouring lyric characters. Each
transformation validates source fidelity.

Flow, Minimal, Cascade, Object, Functional and Hybrid use immutable `FormatOptions`
configured with TOML.
Connector/phrase-start lists, indentation, joiner, semicolons and phrase threshold
can change independently of playback. Pronouns, emotion, connectors and operators
receive Rich spans separately from formatting.

Object and Functional use source words as call heads and arguments. Conditional
phrases and ordinary verse lines can introduce up to `block_body_lines` contiguous
lines. Punctuation and phrase starters guide the split, and blank lines keep
groups within a stanza. Object renders braces and Functional renders arrow
chains. Hybrid picks from those layouts and adds variants with deeper arrow
continuations. Each lyric group keeps its layout through the closing line, and
the playback view keeps the same random seed while the track is loaded.
Consecutive repeated lines form groups marked with `↻` and retain their
original timing. Configurable lead words, call verbs and continuation endings
guide the formatting.

Word intervals use line windows, token lengths and punctuation. Simultaneous
lines share a window in source order. Limit windows to avoid typing across long
instrumental gaps; subdivide word intervals across characters. A monotonic array
is queried with binary search every frame. Positive manual offset adds to
position, revealing earlier. Unsynced lyrics show in full with an explicit label.

## Rendering and shutdown

A custom ScrollView renders only visible rows. Completed text stays in the
document; future text is excluded from rendered strips. The current row has a
background and blinking cursor. A fixed line-number gutter remains visible during
horizontal scrolling. Rich cell widths handle wide Unicode characters. Automatic
scrolling follows cursor movement, not its blink; `f` enables free scrolling.
Modal screens retain references to the live editor.

Themes and syntax are independent. Data uses literal Rich text, never interpolated
markup. Theme/style/offset/contact changes persist through atomic owner-readable
config files. Shutdown cancels workers, reaps AppleScript children and closes HTTP
resources. A live playback error leaves already revealed text visible and frozen.

## Validation and limits

The suite exercises actual Textual headless interactions, provider/cache failures,
preservation invariants, race suppression and deterministic timing. Network tests
use mock transports. Real Spotify state detection was smoke-tested with Spotify
closed; live singing accuracy needs testing in the user's session.

No sample-accurate timing or semantic understanding is claimed. Line timestamps
cannot determine exact sung delivery; an offset corrects a consistent shift but
not differences in phrasing. A repeat and a seek to the beginning intentionally
produce equivalent reveal behaviour.

LRCLIB API reference reviewed: https://lrclib.net/docs.txt.
