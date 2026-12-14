# lyricode

Spotify lyrics, written as source code. A local macOS terminal app built with
Python, Textual and Rich. Spotify controls playback; Lyricode reads its state
through AppleScript and obtains lyrics only from LRCLIB.

## Start

Requires Python 3.11+ and Spotify desktop in `/Applications` or `~/Applications`.
From this project folder:

```sh
./run.command
```

You can also double-click `run.command` in Finder. The launcher creates `.venv`
and installs dependencies if needed, then opens the editor. Installation needs
PyPI access; the running app contacts only LRCLIB. No Spotify developer account,
Web API, LLM or backend is used.

Try the offline demo, with original synthetic lyrics:

```sh
./run.command --demo
```

Once dependencies are installed, the demo needs no network or Spotify. Space
pauses/resumes it; Left/Right seek five seconds. Use Spotify to control live music.

Manual installation:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/lyricode
```

macOS may ask to let your terminal control Spotify. Allow this to read playback.
If denied, check **System Settings → Privacy & Security → Automation** for the
terminal or application launching Python. Lyricode does not launch Spotify,
change playback, or request Accessibility or microphone access.

## Keyboard

| Key | Action |
| --- | --- |
| `t` | Cycle Midnight, Ember and Phosphor themes |
| `s` | Cycle Flow, Minimal, Cascade, Object, Functional and Hybrid syntax |
| `[` / `]` | Reveal 0.1 seconds later / earlier |
| `0` | Reset the manual timing offset |
| `f` | Toggle automatic cursor following |
| Up / Down / PgUp / PgDn | Scroll revealed source |
| `r` | Refresh this recording's lyrics; restart the demo |
| `o` | Toggle offline cache mode |
| `c` | Edit LRCLIB client contact |
| `?` or `h` | Show help |
| `q` or Ctrl+C | Quit and restore the terminal |

Previously revealed text stays visible. Backward seeks retract later text;
forward seeks reveal earlier text immediately. Track changes replace the document,
and repeats restart its reveal. Late lyrics responses are discarded after track
changes. Pause freezes typing; unavailable/stale playback observations stop the
clock from advancing indefinitely.

Timing is approximate: LRC supplies line timestamps, and Lyricode estimates word
and character timings within each line. Long instrumental gaps do not stretch
out typing. Positive offset means earlier reveal. Unsynced lyrics are labelled
and shown in full. Instrumental, missing, offline and provider-error states have
distinct messages.

## Experiment with formatting

Rules insert punctuation and whitespace while preserving every non-whitespace
source character, including order, case, punctuation and contractions. Keywords
such as `when` appear only when already present in the lyrics. No functions,
variables or classes are invented.

```sh
.venv/bin/lyricode --preview examples/original.lrc --style flow
.venv/bin/lyricode --preview examples/original.lrc --style minimal
.venv/bin/lyricode --preview examples/original.lrc --style cascade
.venv/bin/lyricode --preview examples/styles.txt --style object
.venv/bin/lyricode --preview examples/styles.txt --style functional
.venv/bin/lyricode --preview examples/styles.txt --style hybrid
```

Flow uses phrase parentheses and connector-led blocks. Minimal joins words with
dots. Cascade splits phrases with an indented `=>`. Every style maps displayed
characters to the original lyrics so inserted syntax follows the playback clock.

Object groups phrases into parenthesised calls and brace blocks with indented
body lines. Functional uses the same phrase breaks for arrow chains such as
`and(darling) => ...`. Both can group ordinary verse lines and use existing
phrases like `while` or `every time` as block heads. The `↻` marker identifies
consecutive repeated lines, each revealed at its own timestamp.

Hybrid combines brace blocks with arrow-led body lines. Long phrases inside an
arrow line can break onto a second, deeper `=>` line.

Start directly in one of these styles:

```sh
./run.command --style object
./run.command --style functional
./run.command --style hybrid
```

The editor tab shows the current style. Press `s` to cycle all six styles. The
new styles' body length, lead words, call verbs and continuation endings can be
adjusted in the `[formatting]` section of your config; see the example file.

## Settings and privacy

Settings load from `--config FILE`, then `LYRICODE_CONFIG`, then
`./lyricode.local.toml` if present, otherwise
`~/Library/Application Support/lyricode/config.toml`.

Offline mode uses cached lyrics and needs no contact details. For online lookups,
LRCLIB asks for a project URL or email in the app's User-Agent. Set it with `c`
if you switch to online mode. The project's `lyricode.local.toml` is excluded
from Git and the package.

See [config.example.toml](config.example.toml) for theme, offset, polling interval,
cache path, offline mode and formatting rules. Theme/style/offset changes are
saved locally. There is no telemetry or listening-history log.

Useful launch options:

```sh
.venv/bin/lyricode --theme ember --style cascade --offset 0.3
.venv/bin/lyricode --offline
.venv/bin/lyricode --once --json
.venv/bin/lyricode --diagnose --interval 1
```

Lyrics are cached in `~/Library/Caches/lyricode/lyrics.sqlite3` by title, artist,
album and duration. Lyrics/instrumental records expire after 30 days; missing
records after one day. Offline mode can use expired records. Temporary network
errors are not cached as missing, and stale cached lyrics remain usable during
provider failures. Requests are sequential, have timeouts and honour LRCLIB's
`Retry-After` across tracks. Corrupt/unwritable caches do not stop the app. To
remove cached lyrics, quit and delete that SQLite file.

## Tests and architecture

```sh
.venv/bin/python -m unittest discover -s tests -v
```

Tests cover AppleScript errors, cache/HTTP behaviour with mocked LRCLIB responses,
exact source preservation, deterministic timing, and real Textual headless
keyboard/rendering interactions. Fixtures contain original synthetic phrases.

For hands-on testing, play a Spotify song, pause/resume, seek both ways, skip and
repeat it. Confirm the duration against Spotify and adjust `[` / `]` if needed.
Ads, remote playback, local tracks and unusual recordings can provide incomplete
metadata; lyrics availability and timing depend on LRCLIB.

See [architecture](docs/ARCHITECTURE.md) and
[licensing/distribution notes](docs/DISTRIBUTION.md). This is a personal prototype;
public distribution still requires resolving Spotify terms and lyric rights.
