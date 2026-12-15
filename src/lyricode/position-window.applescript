use framework "AppKit"
use scripting additions

on run {targetTTY, corner, widthArgument, heightArgument}
    set allScreens to current application's NSScreen's screens() as list
    set primaryScreen to first item of allScreens
    set {{screenX, screenY}, {screenWidth, screenHeight}} to (primaryScreen's frame()) as list
    set {{visibleX, visibleY}, {visibleWidth, visibleHeight}} to (primaryScreen's visibleFrame()) as list
    set primaryTop to screenY + screenHeight

    set windowWidth to my minimum(widthArgument as integer, visibleWidth)
    set windowHeight to my minimum(heightArgument as integer, visibleHeight)
    -- AppKit measures y from the bottom. Terminal bounds measure from the top.
    set windowLeft to visibleX
    set windowTop to primaryTop - visibleY - visibleHeight
    if corner ends with "right" then set windowLeft to windowLeft + visibleWidth - windowWidth
    if corner starts with "bottom" then set windowTop to windowTop + visibleHeight - windowHeight
    tell application "/System/Applications/Utilities/Terminal.app"
        repeat with candidateWindow in windows
            repeat with candidateTab in tabs of candidateWindow
                if tty of candidateTab is targetTTY then
                    set matchingWindow to window id (id of candidateWindow)
                    -- Terminal reads global bounds but sets y relative to the window's current display.
                    set originalBounds to get bounds of matchingWindow
                    set yOffset to my terminalYOffset(originalBounds, allScreens, primaryTop)
                    set adjustedTop to windowTop + yOffset
                    set bounds of matchingWindow to {windowLeft as integer, adjustedTop as integer, ¬
                        (windowLeft + windowWidth) as integer, (adjustedTop + windowHeight) as integer}
                    return bounds of matchingWindow
                end if
            end repeat
        end repeat
    end tell
    error "Lyricode's Terminal window was not found."
end run

on terminalYOffset({windowLeft, windowTop, windowRight, windowBottom}, allScreens, primaryTop)
    set largestOverlap to 0
    set yOffset to 0
    repeat with candidateScreen in allScreens
        set {{screenX, screenY}, {screenWidth, screenHeight}} to (candidateScreen's frame()) as list
        set topOffset to screenY + screenHeight - primaryTop
        set sharedWidth to minimum(windowRight, screenX + screenWidth) - maximum(windowLeft, screenX)
        set sharedHeight to minimum(windowBottom, screenHeight - topOffset) - maximum(windowTop, -topOffset)
        if sharedWidth > 0 and sharedHeight > 0 and sharedWidth * sharedHeight > largestOverlap then
            set largestOverlap to sharedWidth * sharedHeight
            set yOffset to topOffset
        end if
    end repeat
    return yOffset
end terminalYOffset

on minimum(firstNumber, secondNumber)
    if firstNumber < secondNumber then return firstNumber
    return secondNumber
end minimum

on maximum(firstNumber, secondNumber)
    if firstNumber > secondNumber then return firstNumber
    return secondNumber
end maximum
