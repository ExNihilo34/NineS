## In short
A trip now has a list to tick off, and searching for places that are open no longer shows closed ones.

## What changed, file by file
- `services/checklist.py` (new), `Trip.todo` in `services/trip.py`, `trip_todo` in `services/desk.py`: the list lives inside the trip. The first list is plain reminders plus the plug type from NineS's own table, no AI. An older NineS ignores the new field.
- `trip_heads_up`: the notes 14, 7 and 1 days before say what is left.
- `desktop/qml/pages/GetReady.qml`, `NineS/Ring.qml` (new): what is due comes first, a ring shows how far along you are, on Trips and on Today.
- `services/desk.py` (`nearby`, `open_first`): on the free map more places are fetched, closed ones are dropped, and places without hours are marked "Hours not known". `nearby_advice` gets the list on screen.
- `Nearby.qml`: six tiles that follow the local hour, and a card to scout the next destination.

## Checked
- In the window: starting a list, ticking, adding, searching for food at 3 AM.
- 815 passed.

## Iteration log entry
- "Get ready" list per trip, Nearby ideas by the hour, an honest "open now" on the free map.
- Tests: 815 passed.
