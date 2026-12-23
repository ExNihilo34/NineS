## In short
The saved trail was only a picture. Now it can be played back, and a new "Looking back" view in the Journal says where the time went.

## What changed, file by file
- `services/shapes.py`: `lookback` (miles per day and hour, top addresses, records, flights counted apart), `without_jumps` (a false spot of under two hours that would need an impossible speed is left out), `clock_there` (hours on the clock of the place).
- `services/desk.py`, `desktop/saved.py`: the `lookback` action, live and offline; the map uses the cleaned trail; saved trips have readable dates and a countdown.
- `desktop/mapview.py`: `replay` (0 to 1, -1 off) and `head()`. Playback runs by distance, so a night takes a blink.
- `desktop/qml/pages/LookBack.qml` (new), `MapPage.qml` (glass player bar; a chosen stop survives a refresh), `Journal.qml`, `Palette.qml`, `Toolkit.qml` (no errors while NineS is off).
- `tools/desk_drive.py`: draws on one thread and says where it hangs instead of hanging.

## Checked
- Driven like a person: play, pause, speed, back; the three periods; a place clicked through to its stop on the map.
- With the engine stopped: eight screens looked at, no Qt message.
- 771 passed.

## Iteration log entry
- Looking back, trail playback, false GPS jumps removed, better offline trips.
- Tests: 771 passed.
