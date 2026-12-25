## In short
The Trips page now works like Here: the map stays, and a panel beside it shows all trips or one of them.

## What it was like
A trip was one long page of eight cards under a strip of map. Choosing a stop scrolled the page up to the strip. On a 3440-pixel screen the plan's lines were one third text and two thirds empty.

## What changed, file by file
- `desktop/qml/pages/Trips.qml`: map, panel, tabs (Days, Get ready, Good to know); from 1400 pixels on the last two have a panel of their own at the right. "All" lists the days with their stops instead of the plan as one text. "Open the day's route" (Google Maps, walking when every step is under 1.6 miles).
- `services/shapes.py`: a day written as a list ("- **Morning:** ...") becomes a timeline too.
- `desktop/mapview.py`: lines without clock times (a plan) can be drawn.
- `Theme.qml`: `wash()` understood only color values; the timeline gave it text, so its sun and moon circles were black. Since 3.3.0.
- `Card.qml`: `flat`, for use inside a panel. `Fmt.qml`: `apart`, `route`.
- `tools/demo_home.py`: the invented plan has real sights with map links.

## Kept
Edit, remove, bring back, main trip, write and change the plan, earlier plan, copy, Discord thread, notes, get-ready list, forecast, usual weather, money, plugs, emergency number, visas and packing.

## Checked
- Add, note, start the list, tick, remove and bring back a trip, by hand on invented data; dark and light, 960 x 640, 1340 x 880, 2560 x 1300.
- 868 passed.

## Iteration log entry
- Goal: see a day, not a page of cards.
- Look upgrade: numbered stops joined on a full-window map; countdown list on a world map; the timeline's colors work.
- Ease-of-use upgrade: one click opens a day's route; days and preparations side by side on wide screens.
- Tests: 868 passed.
