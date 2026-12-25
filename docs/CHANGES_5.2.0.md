## In short
Everything in the window can be larger: 110, 125 or 150 percent.

## What it was like
The window followed the size set in Windows and nothing else. Small gray lines were hard to read from a chair farther away, and making them larger meant changing every other program too.

## Two layouts, one task
The task: "Read the day's plan without leaning forward." One way made only the letters larger. The other makes everything larger: letters, buttons, spaces and pins. The second was chosen, because larger letters alone would have cut off labels in the narrow panels. The price is that the window has to close and come back once, which takes about a second.

## What changed, file by file
- `desktop/app.py`: the chosen size is handed to Qt before the first window; `setTextSize` closes the window and starts it again at the same spot. Sizes without room for the smallest window are not offered. If the screen is smaller next time, the window starts at 100 percent instead of growing past its edges. A scale somebody set for Qt themselves is left alone.
- `desktop/qml/pages/Settings.qml`: the choice, under "This window"; also in Ctrl+K.
- `desktop/qml/Main.qml`: the smallest height is 580 instead of 640.

## Checked
- The real start, twice in a row, on an invisible screen: 100 to 125 percent and back, same outside size, same page.
- By hand on invented data at 150 percent (first screen, costs, writing a note) and at 960 x 580.
- `tools/desk_access.py`: 0 things to fix.
- 1006 passed.

## Iteration log entry
- Goal: readable from farther away.
- Look upgrade: the whole window in four sizes.
- Ease-of-use upgrade: one choice in the settings instead of a Windows-wide change.
- Tests: 1006 passed.
