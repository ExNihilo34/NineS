## In short
During a trip the first screen answers "what now?" from your own plan, and a trip can be saved as a calendar file.

## What it was like
The plan of the day was three clicks away: Trips, the trip, the day. Here showed the trip only as a countdown, also while you were on it.

## Two layouts, one task
The task: "I am done at the viewpoint. Where next, and how do I get there?" One layout put a banner with the next stop above everything. The other put the whole day in the panel as a line of stops with the next one opened up. The second was chosen: it also shows how much of the day is left, and a stop can be skipped by ticking it. The price is height: on a small window the quick searches move below the fold.

## What changed, file by file
- `services/today.py` (new): `plan_of` (the stops of today, seen or not, and the next), `local_date` (the date at the place), `calendar_file` (.ics). Entries are all-day ones on purpose: the plan says morning and evening, so exact hours would be made up.
- `services/trip.py`: a trip remembers what was ticked by hand (`been`). An older NineS ignores the field.
- `services/desk.py`, `desktop/saved.py`: `overview` carries `today`; `trip_been`, `trip_calendar`.
- `desktop/qml/pages/Glance.qml`, `Here.qml`: the day in the panel, its numbers on the map, and the view set on you and the next stop.
- `Theme.ink`, `ink_on`: numbers on light dots are dark, on deep dots white.
- `tools/demo_home.py`: the invented traveler is on the second day of the trip.

## Checked
- By hand on invented data: tick a stop, look at a stop, whole day, in dark and light, 960 x 640 and 1340 x 880. The Save window of Windows for the calendar file was not driven.
- 898 passed.

## Iteration log entry
- Goal: the day you are on, first.
- Look upgrade: the day as a line of stops, the next one in gold, on the panel and on the map.
- Ease-of-use upgrade: one click from the first screen to the way there; the trip in your calendar.
- Tests: 898 passed.
