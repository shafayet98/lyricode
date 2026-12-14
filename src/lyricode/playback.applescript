use framework "Foundation"
use scripting additions

set payload to current application's NSMutableDictionary's dictionary()
payload's setObject:"not_running" forKey:"state"
payload's setObject:0 forKey:"position_seconds"
payload's setObject:(current application's NSNull's null()) forKey:"track"

-- Python replaces this placeholder with a discovered, escaped application path.
-- Checking running before any property reads avoids launching Spotify.
tell application "__SPOTIFY_APP__"
    if it is running then
        set initialState to player state as text
        payload's setObject:initialState forKey:"state"
        set selectedTrack to missing value
        try
            set selectedTrack to current track
        on error errorMessage number errorNumber
            if errorNumber is not -1728 then error errorMessage number errorNumber
        end try

        if selectedTrack is not missing value then
            set trackId to id of selectedTrack
            set trackTitle to name of selectedTrack
            set trackArtist to artist of selectedTrack
            set trackAlbum to album of selectedTrack
            -- Spotify returns milliseconds, despite the installed dictionary's description.
            set trackDuration to (duration of selectedTrack) / 1000.0
            set trackPosition to player position
            if (id of current track) is not trackId then error "Track changed during read" number -2701
            if (player state as text) is not initialState then error "Playback state changed during read" number -2701

            set trackPayload to current application's NSMutableDictionary's dictionary()
            trackPayload's setObject:trackId forKey:"id"
            trackPayload's setObject:trackTitle forKey:"title"
            trackPayload's setObject:trackArtist forKey:"artist"
            trackPayload's setObject:trackAlbum forKey:"album"
            trackPayload's setObject:trackDuration forKey:"duration_seconds"
            payload's setObject:trackPayload forKey:"track"
            payload's setObject:trackPosition forKey:"position_seconds"
        else if initialState is not "stopped" then
            error "Current track is temporarily unavailable" number -2701
        end if
    end if
end tell

-- Foundation handles Unicode, quotes, backslashes and embedded newlines safely.
set jsonData to current application's NSJSONSerialization's dataWithJSONObject:payload options:0 |error|:(missing value)
return (current application's NSString's alloc()'s initWithData:jsonData encoding:(current application's NSUTF8StringEncoding)) as text
