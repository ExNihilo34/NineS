## In short
A place found today can be kept for later. It comes back by itself where it helps: on the map, on the first screen when it is close, in answers, and in the plan of a trip there.

## What it was like
A good place in a search was gone with the next search. The only way to keep one was to copy its name somewhere else.

## What changed, file by file
- `services/keeps.py` (new): the list, in `data/keeps.json` on this PC. At most 500. A file that cannot be read is never written over; a place taken off comes back with its note (the last 20).
- `services/desk.py`: `keeps`, `keep`, `keep_change`, `keep_drop`, `keep_restore`; a trip lists what was kept within 40 miles of it.
- `services/agent.py`: a question asked within 1.5 miles of a kept place (or about a town with one) comes with the list. Never in the shared #break_room or the meeting room.
- `services/trip.py`: kept places come first among the places a plan may use, with their notes.
- `services/categories.py`: museums and galleries are a category of their own. On the free map "artwork" also means every wall panel and plaque, and in Lisbon's old town those filled the whole list.
- `desktop/qml/pages/Kept.qml` (new), `Finds.qml`, `Here.qml`, `Glance.qml`, `Trips.qml`, `Main.qml`; `desktop/saved.py` shows the list while NineS is off.
- `tools/desk_drive.py`, `tools/desk_shots.py`: a rehearsal no longer shows Windows messages on the real desktop.

## Checked
- By hand on invented data: search, keep, write a note, been there, take off, bring back; dark and light, 960 x 640, 1340 x 880, 2560 x 1200; by keyboard.
- 880 passed.

## Iteration log entry
- Goal: what you find stays found.
- Look upgrade: a list grouped by where you will need it, gold pins on every map of the first screen.
- Ease-of-use upgrade: kept places come up by themselves when you are close, and go into the plan of a trip.
- Tests: 880 passed.
