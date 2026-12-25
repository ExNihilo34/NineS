## In short
A journal note is safe at once, an unfinished one is kept, and it can be filed at one of the last stops with one click.

## What it was like
Saving waited for the weather service, about five seconds on a slow evening. If the window was closed in between, the words were gone. A note about the place before this one meant typing its name and picking a day.

## Two layouts, one task
The task: "Write down how lunch was, now that I'm back in the room." One layout kept two empty fields for place and day. The other shows the last stops as buttons, with their hour. The second was chosen: the usual answer is one click, and the fields only appear for "Somewhere else". The price is a slightly taller window.

## What changed, file by file
- `services/journal.py`: the note is written first, the weather is added to it afterwards. A broken weather service can neither delay nor lose it. The answer in Discord still waits for the weather, because it shows it.
- `services/desk.py`: `journal_add` takes a `stop`; nothing has to be looked up on the map for it.
- `services/storage.py`: `set_journal_weather`.
- `desktop/qml/pages/Journal.qml`: the writing sheet, the draft (kept in the window's own settings file on this PC), a pencil on every stop.
- "Cancel" became "Later" for a new note, because nothing is thrown away any more. "Start over" empties it.

## Checked
- By hand on invented data: write, leave, come back, save with Ctrl+Enter, file at an earlier stop. Dark at 1340 x 880, light at 960 x 640.
- 995 passed.

## Iteration log entry
- Goal: never wait for a note and never lose one.
- Look upgrade: the last stops as buttons with their hour instead of two empty fields.
- Ease-of-use upgrade: drafts, and one click for "back then, over there".
- Tests: 995 passed.
