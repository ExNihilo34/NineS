## In short
Ctrl+K finds anything the traveler has saved, not only pages and actions.

## What it was like
A booking code was under Trips, a note in the Journal, a phrase in the Toolkit. Only the Journal had a search of its own, so finding something meant remembering where it was put.

## Two layouts, one task
The task: "What was the code for the house again?" One layout gave every page its own search box. The other puts everything into the box that Ctrl+K already opens. The second was chosen: one place to look, and the kind of each hit stands beside it. The price is a longer list, so each kind shows its five best hits at most.

## What changed, file by file
- `services/recall.py` (new): the search. It reads what the pages show anyway; no index to keep, no model, no internet.
- `services/desk.py`, `desktop/saved.py`: `recall`, with and without the engine.
- `desktop/qml/pages/Palette.qml`: headings "Do", "Yours" and "Or"; hits show the sentence with the found word, their kind and their day.
- `desktop/saved.py`: a saved plan now knows its dates without the engine, so a day opens as that day.

## Checked
- By hand on invented data: search, open a booking, a journal day and a trip day by keyboard. Dark at 1340 x 880 and 3440 x 1440, light at 960 x 640, and with the engine off.
- Once, in the widest window, the test pictures stayed on the old screen for some seconds. Two exact repeats did not show it again; it is on the list of open problems.
- 991 passed.

## Iteration log entry
- Goal: find anything again without knowing where it is.
- Look upgrade: a search list with headings, two lines per hit and the day at the right.
- Ease-of-use upgrade: one box instead of three pages.
- Tests: 991 passed.
