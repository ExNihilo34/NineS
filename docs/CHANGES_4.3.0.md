## In short
The journal reads like a diary with a map beside it: one list of days, the walk of the day you are reading, and entries you can correct.

## What it was like
Entries and "Places you stayed" were two separate lists of boxes, 940 pixels wide on an empty page. To see where something happened you had to leave the journal, and a typing mistake stayed forever.

## Two layouts, one task
The task: "What did we do on Sunday, and where was that?" One layout kept full-width entries with a small map inside each day; the other keeps one list and one large map that follows the reading. The second answers it without opening anything, and it is how Here and Trips already work. The price: text lines are shorter, so a long digest needs more scrolling.

## What changed, file by file
- `desktop/qml/pages/Journal.qml`: rebuilt. The two lists became one, by day; search looks through both. "Places you stayed" is gone as a separate list because every stop is now on its day.
- `desktop/qml/pages/LookBack.qml`: a day in the calendar opens that day in the journal.
- `services/desk.py`: `day_trail` (one day, midnight to midnight on the clock of that place), `journal_edit`, `journal_remove`, `journal_restore`. A new entry comes back with its time zone, so it is filed under the right day at once.
- `services/storage.py`: entries taken out move to a table of their own in the same step, so nothing is ever in both or in neither.
- `services/shapes.py`: `day_span`; "days with your phone" could say "8 of 7" when the place was already in tomorrow.
- `desktop/saved.py`: the day's walk also shows while NineS is off.

## Checked
- By hand on invented data: read, pick a stop, pick a note, search, write, change, take out, undo, from the calendar to a day; dark and light; 960 x 640, 1340 x 880, 3440 x 1440. The keyboard walk finds nothing to fix.
- 887 passed.

## Iteration log entry
- Goal: a journal you can read as days, and correct.
- Look upgrade: one line of time with numbered stops and golden notes, and the day's walk on a map that follows.
- Ease-of-use upgrade: change, take out, undo; the calendar leads into the days.
- Tests: 887 passed.
