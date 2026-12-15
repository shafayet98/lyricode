# Lyricode

**Your playlist, in source code.**

Watch Spotify lyrics type themselves into your macOS terminal in six syntax
styles. Lyricode follows Spotify playback through AppleScript and fetches synced
lyrics from LRCLIB.

![Lyricode types synced lyrics, switches syntax styles, and toggles lyrics-only view in the terminal](docs/media/lyricode-demo.gif)

[Try the offline demo](#get-started-on-macos) · [Compare syntax styles](#experiment-with-formatting) · [English, 한국어, 日本語](#english-한국어-日本語)

## Get started on macOS

Install Git and Python 3.11 or newer. Clone Lyricode and try the demo from Terminal.

```sh
git clone https://github.com/shafayet98/lyricode.git
cd lyricode
./run.command --demo
```

The first launch creates `.venv` and downloads Python dependencies from PyPI.
After installation, the demo runs offline with original lyrics and needs no
Spotify account or contact details. Press Space to pause or resume, Left or
Right to seek, `s` to change syntax, and `q` to quit.

### Follow a song in Spotify

1. Install Spotify desktop in `/Applications` or `~/Applications`, then open it
   and play a song.
2. From the cloned folder, run `./run.command`. You can also double-click
   `run.command` in Finder.
3. If macOS prompts you, allow your terminal to access Spotify. If you previously
   denied access, check **System Settings → Privacy & Security → Automation**.
4. For online lyric lookups, enter a public project URL or contact email when
   prompted. You can open the prompt again with `c`. Lyricode sends the contact
   to LRCLIB as part of its request identification.

Use Spotify to control playback. Lyricode reads the current track and types the
matching lyrics when they are available. Press `0` to reset the timing if lyrics
appear too early or too late after adjusting the offset.

### Open lyrics automatically with Spotify

From the project folder, run this once:

```sh
./run.command --auto-launch enable
```

Start or resume a song in Spotify desktop. A macOS login agent opens a Terminal
window in lyrics-only view. Press `h` to show or hide the title and controls.
If a Lyricode window is already following Spotify, it continues to show the
lyrics as you change songs. After quitting Lyricode, pause and resume Spotify
to open it again.

To set where the window opens, edit these top-level settings in
`lyricode.local.toml` above `[formatting]`:

```toml
window_corner = "bottom-right"
window_width = 720
window_height = 480
```

The corner can be `top-left`, `top-right`, `bottom-left` or `bottom-right`.
The width and height are in macOS points. Lyricode fits the window inside the
usable area of your primary display. Edits apply the next time Spotify opens it.
If you enabled auto-launch before window placement was added, run
`./run.command --auto-launch enable` once to update the launcher.

If macOS prompts you on the first launch, allow Terminal to control Spotify.
If you move the project folder, run the enable command from its new location.
Use `./run.command --auto-launch status` to check the agent or
`./run.command --auto-launch disable` to turn it off. For a one-time launch in
lyrics-only view, use `./run.command --lyrics-only`.

### Use cached lyrics offline

```sh
./run.command --offline
```

This mode follows Spotify and uses lyrics saved by previous online lookups.
A fresh install starts with an empty cache. Use the demo to try the effect
without fetching lyrics, or press `o` to switch back to online lookups.

### Manual installation

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/lyricode --demo
```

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
| `h` | Hide or show the title, controls and line numbers |
| `?` | Show help |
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

## English, 한국어, 日本語

The editor, keyboard help, and offline demo are available in English, Korean,
and Japanese. Each demo includes synced lyrics in its own language.

```sh
./run.command --demo --language ko  # 한국어
./run.command --demo --language ja  # 日本語
```

Set `language = "en"`, `"ko"`, or `"ja"` in `lyricode.local.toml` to choose the
language for future launches, including Spotify auto-launch. Live lyrics appear
in the language of the matching LRCLIB recording.

## Experiment with formatting

All six styles below use the same excerpt and Midnight theme.

| Flow | Minimal |
| --- | --- |
| [![Flow groups phrases in parentheses and draws connector-led blocks](docs/media/flow.png)](docs/media/flow.png) | [![Minimal joins the lyric words with dots](docs/media/minimal.png)](docs/media/minimal.png) |

| Cascade | Object |
| --- | --- |
| [![Cascade splits lyric phrases into indented arrows](docs/media/cascade.png)](docs/media/cascade.png) | [![Object uses dotted calls and indented brace blocks](docs/media/object.png)](docs/media/object.png) |

| Functional | Hybrid |
| --- | --- |
| [![Functional strings lyric phrases together with arrows](docs/media/functional.png)](docs/media/functional.png) | [![Hybrid mixes calls, braces and nested arrows](docs/media/hybrid.png)](docs/media/hybrid.png) |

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

Hybrid varies the layout across lyric groups, including repeated phrases. It
mixes brace blocks, arrow chains and deeper `=>` continuations for long phrases.
Loading a track picks a fresh mix. Seeking and changing themes use the same
layout for the current track.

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

See [config.example.toml](config.example.toml) for language, theme, offset, polling
interval, cache path, offline mode and formatting rules. Theme/style/offset changes are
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
