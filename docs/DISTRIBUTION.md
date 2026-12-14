# Distribution and licensing review

Initial review: 14 December 2026. This is a personal local prototype; this review
does not establish permission for the planned full lyrics experience.

## Spotify

The Australian user terms grant personal, non-commercial access and restrict
redistribution of the service/content. Third-party compatibility is not guaranteed:
https://www.spotify.com/au/legal/end-user-agreement/

The developer policy served during review explicitly restricts integration with
third-party lyrics and synchronising recordings with visual media (III.5–6):
https://developer.spotify.com/policy

That page says it is effective 7 January 2027, which is after this review date.
Check the version effective at release time and determine whether/how developer
terms apply to the local AppleScript integration. Do not assume that avoiding the
Web API or using the app privately establishes compliance. Resolve applicability
and any required permission before distributing the combined experience.

Phase 1 only reads local playback properties. It does not obtain Spotify audio,
Spotify lyrics or artwork, control playback, or use the Web API.

## LRCLIB and lyrics

LRCLIB documents anonymous API access, client identification and rate-limit rules:
https://lrclib.net/docs.txt

API availability is not a grant of rights to redistribute or transform every
underlying lyric. Review lyric display, adaptation and cache rights before
distribution. Do not bundle commercial lyrics, cached responses or third-party
screenshots as examples or test fixtures. A service's software license and the
copyright in contributed lyrics are separate questions; no lyric rights clearance
has been established by this initial documentation review.

## Application and dependencies

The integrated prototype uses the Python standard library, macOS system
facilities, Textual, Rich and HTTPX.
The application has no distribution license assigned yet; choose one before
publishing rather than applying an unsolicited license to the user's project.

Textual and Rich use the
MIT license, which requires preserving the relevant copyright and permission
notices in distributed copies/substantial portions:

- https://github.com/Textualize/textual/blob/main/LICENSE
- https://github.com/Textualize/rich/blob/main/LICENSE

Review actual dependencies and transitive notices before distribution. HTTPX
uses the BSD 3-Clause license:
https://github.com/encode/httpx/blob/master/LICENSE.md

Dependency licensing does not clear Spotify usage or lyric rights. The private
`lyricode.local.toml` contact settings and cached lyrics must not be bundled in a
public release. Demo phrases and the example LRC were created for this prototype.
