ObjC.import("AppKit");
ObjC.bindFunction("flock", ["int", ["int", "int"]]);

const spotifyBundle = "com.spotify.client";
let launcher;
let lockPath;
let wasPlaying = false;

function windowIsOpen() {
    const handle = $.NSFileHandle.fileHandleForReadingAtPath(lockPath);
    if (handle.isNil()) return false;
    try {
        const lockExclusiveNonBlocking = 2 | 4;  // LOCK_EX | LOCK_NB
        return $.flock(handle.fileDescriptor, lockExclusiveNonBlocking) !== 0;
    } finally {
        handle.closeFile;
    }
}

ObjC.registerSubclass({
    name: "LyricodePlaybackObserver",
    methods: {
        "playbackChanged:": {
            types: ["void", ["id"]],
            implementation(notification) {
                const state = ObjC.unwrap(notification.userInfo.objectForKey("Player State"));
                if (typeof state !== "string") return;
                const playing = state.toLowerCase() === "playing";
                if (playing && !wasPlaying) {
                    if (!windowIsOpen()) {
                        const task = $.NSTask.launchedTaskWithLaunchPathArguments(
                            "/usr/bin/open", ["-b", "com.apple.Terminal", launcher]
                        );
                        task.waitUntilExit;
                        if (task.terminationStatus !== 0) return;
                    }
                }
                wasPlaying = playing;
            },
        },
        "applicationTerminated:": {
            types: ["void", ["id"]],
            implementation(notification) {
                const app = notification.userInfo.objectForKey($.NSWorkspaceApplicationKey);
                if (ObjC.unwrap(app.bundleIdentifier) === spotifyBundle) wasPlaying = false;
            },
        },
    },
});

function run(args) {
    [launcher, lockPath] = args;
    const observer = $.LyricodePlaybackObserver.alloc.init;
    $.NSDistributedNotificationCenter.defaultCenter.addObserverSelectorNameObjectSuspensionBehavior(
        observer, "playbackChanged:", `${spotifyBundle}.PlaybackStateChanged`, $(), $.NSNotificationSuspensionBehaviorDeliverImmediately
    );
    $.NSWorkspace.sharedWorkspace.notificationCenter.addObserverSelectorNameObject(
        observer, "applicationTerminated:", $.NSWorkspaceDidTerminateApplicationNotification, $()
    );
    $.NSRunLoop.currentRunLoop.run;
}
