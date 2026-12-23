# NineS 3.1.0: frosted glass, readable hours

## In short
- **Look:** cards over maps are real frosted glass (the map shows through, blurred), and the page goes out of focus behind dialogs and the command palette.
- **Opening hours in plain words:** "Open until 7 PM", "Opens at 7 AM", "Closed, opens Monday 10 AM", in the time zone of the place. Anything unusual is shown as it is, never guessed.
- **Chat:** requests NineS writes itself (phrases, nearby, trip preparation) now read as what was asked.
- **Trips:** the last-day calendar opens at the first day and refuses earlier days; a field that can't be used yet looks like it.
- **Journal:** places you stayed are named by street address; previews skip headings and bullets.
- **New check:** `tools/desk_drive.py` uses the window like a person (clicks, types, waits) from a small script.

## What changed, file by file
- `services/hours.py` (new): reads the everyday part of OpenStreetMap's opening hours; `None` for the rest.
- `services/desk.py`: hours at the place's own clock; `services/shapes.py`: `turn_dict`, used by both the live and the offline chat.
- `desktop/qml/NineS/Card.qml` (`backdrop`), `Theme.qml` (`sheets`, `veil`), `Sheet.qml`, `Palette.qml`, `Main.qml`, `DateField.qml` (`from`), `Chip.qml`; pages Today, Map, Nearby, Trips, Journal, Engine.
- `desktop/richtext.py`: `preview`. `tools/desk_drive.py` (new).

## Checked
The window was driven through check-in, a new trip with dates, notes, removing and restoring it, a journal entry, search, chat, phrases, settings and every tab, at 1340x880 and 980x660, without a complaint from Qt.

## Iteration log entry
- Goal: use the new window like a person and fix what gets in the way.
- Did: readable opening hours; clean chat; better dates; a tool that drives the window.
- Look upgrade: frosted glass over maps, focus blur behind dialogs.
- Ease-of-use upgrade: "Open until 7 PM"; calendars that open where they should.
- Tests: 758 passed.
