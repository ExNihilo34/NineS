## In short
NineS knew the rain chance for the current hour only. Now it knows the next 24 hours and says what they mean.

## What changed, file by file
- `services/weather_currency.py` (`get_hours`): 24 hours from Open-Meteo in the place's own time, kept 30 minutes; an older reading bridges a short outage.
- `services/outlook.py` (new): the hours in plain sentences, without AI: rain, warmth, what to wear between 7 AM and 10 PM.
- `services/agent.py`: chat, briefings and the morning brief get that line; "Rain chance" is now labelled "this hour", which it always was.
- `desktop/qml/NineS/Hours.qml` (new) and `Today.qml`: the chart. Temperature and rain each have their own strip, night is shaded, the mouse shows every hour.
- `desktop/qml/pages/Welcome.qml` (new): three first steps, shown only until NineS knows a place and a trip.
- `Main.qml`: the page list has its even margins back (the bell had pushed it wider in 3.8.0).

## Checked
- In the window, dark and light, wide and narrow; asked in the chat whether a 1 PM walk stays dry.
- 824 passed.

## Iteration log entry
- Hour-by-hour weather with a plain sentence, also in chat and briefings; a welcome for the first start.
- Tests: 824 passed.
