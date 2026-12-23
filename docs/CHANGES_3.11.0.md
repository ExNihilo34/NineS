## In short
The list to get ready is needed most away from the PC, so it now works on Discord too.

## What changed, file by file
- `bot.py`: `/trip ready` with `ReadyView`: a card with what is due, what is left and what is done, and one menu whose picks are the things that are done. Only the owner can use it. Trips with more than 25 things show the first 25 in the menu (Discord's limit); the rest stay as they are.
- `services/trip.py`: the countdown notes name `/trip ready`.
- `desktop/qml/NineS/Fmt.qml`, `Today.qml`, `Nearby.qml`: greeting and ideas go by the traveler's own hour. Found with the invented traveler: 11:31 AM in Lisbon said "Up late".
- `services/desk.py`: the first hour of the weather chart is the measured weather, so it can't disagree with the card above it.
- `tools/demo_home.py` (new): NineS with an invented week in Lisbon. `README.md` has pictures made with it.

## Checked
- The card, the menu, a trip with 31 things, a trip that is gone and a stranger's click: unit tests. The command is inside Discord's limits.
- The invented traveler in the window: Today, Trips, Map, Toolkit; the plain message when the free map servers are down.
- Read through the desktop link once more: local address only, a new key at every start, links open only for web, mail and phone addresses, all text is escaped.
- 831 passed.

## Iteration log entry
- `/trip ready` on Discord, the greeting goes by the traveler's clock, an invented traveler for pictures and trying out.
- Tests: 831 passed.
