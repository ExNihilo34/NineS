# NineS 1.6.0 - a trip planner for the future, and places that are not where you are

Built in a Claude Code cloud session between 2026-11-26 and 2026-11-29 from Owner's handwritten note: "NineS -
build a future trip planner, and ability to reference places that are not the current location." Based on 1.5.1,
the version running on the PC since 2026-11-29 (1.5.0, the meeting-room seat, plus Smith at the table: revision 3
of the shared `services/roundtable.py` and `services/partners.py`, taken over byte for byte, and
`tools/smith_peer.py`). The first build of 1.6.0 was made on 1.5.0 while the usage limit paused the session; it
was moved onto 1.5.1 before it was installed. The installer also accepts a running 1.5.0 or 1.4.0.

## What changes for Owner

**A trip planner that keeps every trip.** Until now NineS remembered one trip. Now it keeps as many as you like
(30 at most), each with its dates, interests, your notes and its day-by-day plan.

- Tell it in chat: "I'm going to Tokyo March 3-10", "save a trip to Lisbon next May", "Rome then Florence in
  June". Or use `/trip add`. Dates are optional: a "someday" trip is fine.
- A saved trip is not planned until you ask ("plan my Tokyo trip", `/trip plan`). The day-by-day plan is the
  long, expensive model call, so it happens only on request (12 a day at most).
- "What trips do I have?" or `/trip list` shows them: happening now, coming up, no dates yet, past.
- Notes and to-dos: "note for Tokyo: book the teamLab tickets", `/trip note`.
- Countdown: NineS posts a heads-up 14, 7 and 1 days before a trip (dates, the forecast once it exists, money
  facts, your notes). One note per milestone, in the daytime only. `/settings set trip_reminders off` stops them.
- `/trip show`, `/trip edit`, `/trip use` (which trip "my trip" means), `/trip remove` and `/trip restore`
  (removing is undoable: the last 20 removed trips are kept).
- `/itinerary` works as before, for the trip in focus. `/itinerary clear` now moves the trip to the trash.
- With several trips saved, NineS knows which one you are ON by where the phone is and today's date.

**Places that are not where you are.** NineS used to answer every question about the area around the phone. Three
of Owner's own sentences it got wrong are now test cases: "Any good spots in wedding?" (asked from another part
of Berlin), "Do a fresh scan of wedding, top spots", and "Can you rebuild my journal digest for the day using the
photos and previous munich location data?".

- Name a place and NineS looks there: a neighborhood, a city, a region, a landmark. "Best ramen in Shinjuku",
  "brief me on Lisbon", "what's the weather in Rome this weekend?". It says how far the place is, uses the
  weather, forecast and money facts of that place, and does not pretend the results are a walk from you.
- A short follow-up ("cheap ones?") stays on that place for half an hour.
- Places you have been: "what did I do in Munich?", "write my journal digest for Munich". NineS reads its own
  record (GPS stops, journal notes) around that place, whenever that was.
- `/nearby`, `/briefing`, `/log` and `/digest` take a `place:`. `/log` also takes `when:` ("yesterday", "11/13")
  for a note about another day; it is filed at noon by that place's clock.
- When the map does not know the place, NineS says so and answers from general knowledge and the web.
- If you are already standing in the place you name, nothing changes: the ordinary search around the phone is
  better (real walking distances).
- `/settings set place_lookup off` switches the whole thing off.
- In #break_room, when Owner asks NineS by name about a place, NineS adds public map facts about it. Nothing of
  his location, trips, journal or chats goes there, as before.

**Smaller things.**
- A slash command that fails now says "Something went wrong on my side" instead of hanging on "thinking...".
- Web search no longer fails the whole reply in countries the search tool has no local results for (Iceland).
- After the update NineS posts one "What's new in 1.6.0" note in #nines, once.

## Cost

- Deciding whether a message is about a trip or another place is done locally first (no model call). Only a
  message that looks like one gets a second look by the model (one short call, counted in the fleet's shared
  chat budget like the answer itself).
- A question about another place costs one map lookup (cached for a day) and the usual place searches there.
- Heads-ups, trip cards and the trip list use no model at all.
- Building a day-by-day plan costs what it did before; it is limited to 12 a day.

## After a rollback

The saved-trips file (`data\trips.json`) is rewritten in a new shape the first time 1.6.0 starts, and the file as
it was is kept beside it as `data\trips.v1.bak.json`. If you roll back, 1.5.1 and older cannot read the new shape
and will show **no saved trip**. Nothing is lost: installing 1.6.0 again brings every trip back, and
`trips.v1.bak.json` is the pre-1.6.0 copy if you want the old version to see the old trip (copy it over
`trips.json` while NineS is stopped).

## Safe next to helpers that start files by themselves

On 2026-11-29 the PC also runs Tank in automatic mode: it may start new `.bat` files it finds under
`C:\AI Agent` without being asked (it started `NineS_v1.5.1\install_service_windows.bat` that way). So in 1.6.0:

- **The launchers inside the version folder do nothing there.** `NineS.bat`, `install_service_windows.bat`,
  `uninstall_service_windows.bat`, `setup_and_test.bat`, `setup_ops_line_windows.bat`, `NineS-ops.bat`,
  `rename_to_NineS.bat` and `_claude_heartbeat_check.bat` were written for the home folder. Started from
  `NineS_v1.6.0` they could set up a second Python environment, re-register or stop the background task, or park
  the live `.env` copy. Each now begins with a guard: if the folder it sits in is named `NineS_v...`, it prints one
  line saying so and ends. In the home folder (`NineS`) they work as before.
- **Installing and going back still need a typed word.** `Install_NineS_v1.6.0.bat` waits for `INSTALL` and
  `Rollback_NineS_from_v1.6.0.bat` for `ROLLBACK`; started without a person they change nothing.
- **A second install changes nothing.** If 1.6.0 is already running, `apply` says so and leaves the install note
  alone, so going back still leads to the version that really ran before.

The backup zip written at install time (`<old version>_before_v1.6.0.zip`, in `_backup_before_claude\` with a copy
in `C:\AI Agent\backups\NineS\`) now also holds the old version's program files, taken from that version's own
file list, next to `CURRENT` and `CHANGELOG.md`. It never holds `.env`, `data`, `logs` or `proposals`.

## What changed in the code

| File | Change |
| --- | --- |
| `services/trip.py` | Store version 2: many trips per traveler, a focus trip, a trash (undo), notes, countdown marks, one step of undo for an itinerary, migration from the old one-trip file with a backup. `Trip` gained `id`, `notes`, `reminded`, `previous_itinerary`, `title()`, `status()`, `countdown()`. The local gate also recognises a named place (`place_signal`). The router knows `plan_trip`, `revise_itinerary`, `list_trips`, `trip_note`, `trip_question`, `place_question`. `plan(..., trip_id=, build=)` saves before it builds. No-model texts: `trip_card`, `trips_overview`, `trip_heads_up`. `active_trip_here` picks the trip you are on. |
| `services/places.py` | New. `PlaceFocus` (a named place: where, what kind, how big, how far), `PlaceResolver` (map lookup, cached a day, never raises), `search_places`, and the context blocks the model reads (`focus_block`, `places_block`, `history_block`, `public_block`). |
| `services/location.py` | `geocode_detail` (what kind of place a name is and how big), `find_nearby_places(raw_query=, cutoff=)` for searches across a city or country. |
| `services/storage.py` | `get_stops_near`, `get_journal_entries_near`, `get_visits_near`, `get_known_place_names`; `add_journal_entry(created_at=)`. No schema change. |
| `services/journal.py` | `log_moment(place=, when=)`. |
| `services/agent.py` | Routing for the new intents, "elsewhere mode" in `ask()` (search and context at the named place, sticky follow-ups, history of past visits, the unlocatable-place fallback), `ask(place=, route=)`, `generate_place_briefing`, `public_place_context`, `log_user_moment(place=, when=)`. One new line in the system prompt. |
| `services/updates.py` | Countdown heads-ups (`_trip_heads_up`, before the GPS check so they work with the phone off), `place_digest`, `build_digest(place=)`. |
| `services/llm.py` | A country the web-search tool refuses as a location is searched without one and remembered for the run. |
| `services/live_config.py` | Settings `trip_reminders` and `place_lookup` (both on). |
| `bot.py` | `/trip` (add, list, show, plan, note, edit, use, remove, restore) with autocomplete; `place:` on `/nearby`, `/briefing`, `/log`, `/digest`; `when:` on `/log`; help pages; the one-time what's-new note (`data\whats_new.json`); `_guarded` around the new and changed commands; place facts for #break_room. |
| `run.py` | Brings the trips file to the new shape at start-up, before Discord connects; wires the place digest. |
| `nines/__init__.py` | `RUNTIME_VERSION = "1.6.0"`. |
| `tools/install_v160.py` | Replaces `install_v151.py`: accepts a running 1.5.1, 1.5.0 or 1.4.0, never touches `.env`, backs up (the old program files, `CURRENT`, `CHANGELOG.md`), switches `CURRENT`, waits for the heartbeat, rolls back to what was running. |
| the eight `.bat` launchers in the version folder | A guard as the first step: started from a folder named `NineS_v...` they print one line and end (see "Safe next to helpers" above). Nothing else in them changed. |

Not changed against 1.5.1: `services/roundtable.py`, `services/fleet_budget.py`, `services/partners.py` (the files
shared with the other agents, hashes pinned by the tests), the database schema, the tracker server, `.env`. No new
dependency and no new `!` command.
