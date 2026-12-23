## In short
Using every remaining button for real turned up a card that could send a taxi to the wrong house. The address on it now never passes through a language model. The Today screen shows the sky as it is.

## What changed, file by file
- `services/taxi.py` (new), `services/agent.py` (`make_hotel_card`, `hotel_tips`), `services/desk.py`, `Toolkit.qml`: the card is laid out from the map's own entry, in the local script when the free map has the same place within 200 m. A city or a neighborhood is refused. Tips for getting back at night come from a web search, without phone numbers.
- `services/location.py`: a place found by name keeps its own address (before: the address nearest to its middle point).
- `services/shapes.py`: `sun_times` (the sunrise equation, within 3 minutes of published times for Seattle, Lisbon and Sydney). `Sky.qml`, `SunPath.qml` (new). They rest when the window is in the background or "Calm motion" is on.
- `desktop/app.py`: `code` makes a QR code on this PC (new small part: segno). Files are suggested in the real Documents folder, also when it lives in OneDrive.
- `services/agent.py`: a self-tuning rule needs at least two messages that show the pattern.
- `TileMap.qml`: "Report a problem" next to the map credit.

## Checked
- By hand on the test copy: opening twice (one window, 200 MB, no processor use while idle), restart from the window, a photo of a menu in the chat, a code proposal, taxi cards for Lisbon and Tokyo.
- 803 passed.

## Iteration log entry
- Living sky, taxi card from map data only, QR code for the phone, stricter learning.
- Tests: 803 passed.
