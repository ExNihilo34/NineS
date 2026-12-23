## In short
The window used to open empty and wait for the engine. It now shows the last Today screen at once.

## What changed, file by file
- `desktop/app.py`: `keepScreen` and `lastScreen`: the last Today screen is kept in `data/desk_screen.json` on this PC (it holds the same private things as the database next to it) and used for at most twelve hours.
- `desktop/qml/Main.qml`: shows it until the engine answers, the greeting says "one moment" meanwhile; a short entrance animation, off with calm animations.
- `tests/unit/test_v3120_window.py` (new): the kept screen, a damaged or old one, a pasted picture, saving a file.

## Checked
- Measured on this PC: Python and Qt 0.5 s, the window 0.6 s, first picture 0.3 s, the engine's data about 0.6 s after that. The last part is what the kept screen hides.
- A spoken phrase through Windows' own player: it loaded, played (muted for the test) and closed.
- 834 passed.

## Iteration log entry
- The window opens with the last Today screen, an entrance animation; sound, pasting and saving tried for real.
- Tests: 834 passed.
