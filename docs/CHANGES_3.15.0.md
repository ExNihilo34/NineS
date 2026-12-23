## In short
The desktop's journal told every time by this PC's clock. A travel journal has to go by the clock of the place.

## What changed, file by file
- `services/zones.py` (new): which time zone a spot is in, from the weather service, asked once per area of about 7 miles and kept in `data/zones.json`. At most four seconds are spent on it for one screen; until a zone is known the PC's clock is used, as before.
- `services/desk.py`, `desktop/saved.py`: journal entries and stops carry their zone, also while NineS is off.
- `desktop/app.py` (`stamp`), `Fmt.qml`, `Journal.qml`, `MapPage.qml`: dates, month headings, times and the trail player use it. Summer time is counted right.

## Checked
- The invented week in Lisbon on this PC (Pacific time): journal, stops and the trail player.
- A slow, broken or silent service and a damaged file: unit tests.
- 854 passed.

## Iteration log entry
- Journal, stops and trail player on the clock of the place.
- Tests: 854 passed.
