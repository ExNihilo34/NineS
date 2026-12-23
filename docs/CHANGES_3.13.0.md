## In short
A trip more than two weeks away had no weather at all, and the planner was told to describe "typical weather" from memory. Both now use weather records.

## What changed, file by file
- `services/usual.py` (new): the trip's dates, three days wider on both sides, in the last five years, from Open-Meteo's historical archive (https://open-meteo.com/en/docs/historical-weather-api; reanalysis of real measurements, about five days behind; the same free service as the forecast). Gives usual day and night temperatures, the extremes, rainy days out of ten (1 mm or more, snow included) and what to pack.
- `services/weather_currency.py`: `get_usual_weather` keeps results two days; two questions at once share one lookup; a "too many requests" answer is asked again once.
- `services/trip.py`: the trip card and the planner's prompt use it. `services/desk.py`: action `trip_usual`.
- `desktop/qml/NineS/Expect.qml` (new) on the Trips page. `Slide.qml` (new): one scroll bar for all pages, gone when nothing scrolls. `Theme.gold` for stars and the sun, which had become brown in the light look.

## Checked
- The real service for Lisbon in January: 60° and 50°, rain on 3 of 10 days. In the window, dark and light.
- Leap days, trips over New Year, a very long trip, a year missing, the service down or refusing: unit tests.
- 844 passed.

## Iteration log entry
- "What to expect" from five years of weather records, on the desktop, in `/trip show` and for the planner; new scroll bars; gold in the light look.
- Tests: 844 passed.
