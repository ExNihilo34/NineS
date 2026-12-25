## In short
The desktop program is rebuilt around one map that stays. Finding a place, asking about it and looking at your day used to be four pages; now they are one.

## Why
A week of NineS's own counters showed a program that was opened and not used. Doing one real thing ("in Alfama, find somewhere to eat and ask about it") took three of the nine pages, and the map was drawn again on each.

## Two layouts, one task
Both were built and tried with the same search in a 1340 x 880 window:
- **A, map first:** a 432-pixel panel over a map that fills the window. All 12 pins are visible, 8 full rows of the list; opening a place, asking and coming back never moves the map.
- **B, list first:** a 700-pixel panel with the map as a side column. The same 8 rows and nothing more in them, while the map loses a third of its width.
A was chosen: the extra width of B showed no extra information. What A costs: long answers wrap earlier, so from 1400 pixels on the conversation has its own column at the right.

## Every older page, and where it went
| Before | Now | |
| --- | --- | --- |
| Today: place, times, brief, check in, hours, days, sun, your day, next trip, good to know, journal | Here | kept, one readable column instead of tiles |
| Today: shortcuts | ideas under the place, by the hour | improved |
| Ask: chat, pictures, pasting, live answers, Stop, copy, start over | Here, conversation | kept; answers without bubbles |
| Nearby: kinds, own words, other cities, open now, pick for me, trip scouting | Here, one box | improved: Enter finds, Ctrl+Enter asks |
| Nearby: result tiles | numbered rows; hovering one lights its pin | replaced: the tiles showed the same three facts in five times the space |
| Map: ranges, cities, stops, playback, stop card | Here, Your trail | kept; stops are now a list by day |
| Trips, Journal, Toolkit | same names | kept |
| How NineS is, Settings | NineS, with tabs | joined |
Nothing was retired. Older names ("nearby", "map") still open the right place from the palette, the icon near the clock and links.

## What changed, file by file
- `desktop/qml/pages/`: `Here.qml` (map, box, panel), `Glance.qml`, `Finds.qml`, `Trail.qml`, `Talk.qml`, `Nines.qml`, `intent.js` (find or ask? and "ramen in Kyoto") replace `Today`, `Nearby`, `MapPage` and `Ask`.
- `desktop/mapview.py`: the map knows which part a panel covers and centers on the free part.
- `desktop/qml/Main.qml`: five pages with names under the icons.
- `Fmt.qml`: "Today" and "Yesterday" go by the calendar of the place, not of this PC (just after midnight in Lisbon, the evening before still stood under "Today").
- `windows/ops_status.ps1`: one slow answer from the phone server is no longer reported as an outage; it asks three times.

## Checked
- The whole task by mouse and keyboard, playback, dark and light, 960 x 640, 1340 x 880, 3440 x 1440, and 960 x 640 at 150 percent scaling; Tab key through every page: 0 things to fix.
- 866 passed.

## Iteration log entry
- Goal: one place for where am I, what is around me, and what do you think of it.
- Look upgrade: a full-window map with a glass panel; labeled navigation; answers as plain text.
- Ease-of-use upgrade: one box for finding and asking; Esc always goes one step back.
- Tests: 866 passed.
