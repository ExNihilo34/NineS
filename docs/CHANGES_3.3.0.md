## In short
Trying every slow feature for real turned up two faults that also exist in 2.11.0: web searches for plans and reports used a piece of NineS's own instructions as the query, and a pre-trip briefing stated that Portugal has 120V and American sockets. Both are fixed at the root. A trip plan is now a timeline.

## What changed, file by file
- `services/websearch.py`: `look_up` / `queries_in`. A long prompt names its searches in plain words; instructions are never searched for. `services/oracle.py` runs them side by side. Used by trip plans, the neighborhood and place reports, the pre-trip briefing and the emergency briefing.
- `services/power.py` (new): plugs and voltage for 71 countries, made by script from two public lists that agree. `services/weather_currency.py`: uses it; 112 for all 27 EU members (source: European Commission); no more "112 or 911" for everywhere else.
- `services/agent.py`: the briefing repeats given facts and says what needs checking.
- `services/shapes.py`: `plan_parts` cuts a day into parts and numbered places. `desktop/qml/pages/PlanDay.qml` (new) draws it, `Trips.qml` puts the numbers on the map. `desktop/saved.py` does the same while the engine is off.
- `bot.py`: `save_plan_thread`, shared by `/itinerary save` and the new button (`trip_thread` in `services/desk.py`).

## Checked
- Real runs against the test copy: plan (33 s, was 67 s; real January 2027 listings), digest, story, pre-trip briefing, offline pack, export, reflection, emergency briefing.
- The thread button was tested with a stand-in for Discord, not on the real server.
- 783 passed.

## Iteration log entry
- Trip plans as a timeline; web searches in plain words; sourced plugs and voltage; a plan kept in Discord from the window.
- Tests: 783 passed.
