# The NineS desktop program

**Open it:** double-click **NineS** in the NineS folder (or *Settings > This window > Add shortcut* to have it on the desktop).
**First time on a PC:** `.venv\Scripts\python.exe <version folder>\tools\install_nines.py desktop <NineS folder>` (about 250 MB).

| Keys | |
| --- | --- |
| Ctrl+K | find a page, an action or anything of yours, or ask |
| Ctrl+1 … Ctrl+5 | the pages |
| Ctrl+F or Ctrl+L | the box: find a place, or ask |
| Enter / Ctrl+Enter in the box | what NineS guessed / always ask |
| Esc | one step back |
| Ctrl+N | what NineS told you by itself |
| F5 | refresh |
| Enter / Shift+Enter | send / new line in the chat |
| Ctrl+V in the chat | paste a picture |

## How it works
The window (`desktop/`, Qt Quick) never touches NineS's data. It asks the running NineS over the *desk link*
(`services/desk.py`), which listens on 127.0.0.1 only. NineS makes a new key at each start and leaves it in
`data/desk_link.json`; requests without it, from a web page, or under another host name are refused. While NineS is off
the window reads the saved data (read only).

## How the window is laid out
Five pages: **Here**, Trips, Journal, Toolkit, NineS. `Here.qml` owns the one map and the box; what the panel shows is a view of
its own (`Glance`, `Finds`, `Kept`, `Trail`, `Talk`) that is given `hub` and draws on `hub.map`. The panel tells the map how much it
covers (`coverLeft`, `coverRight`), so the middle is always the middle of the free part. From 1400 pixels the conversation has its
own column. `app.open("nearby", {what: "cafe"})` and the other older page names still work (`ways` in `Main.qml`).
While a trip with a plan is on, `overview` carries `today` (`services/today.py`): the stops, which are behind you, and `next`.
Bookings live in the trip (`services/bookings.py`, `pages/Bookings.qml`). What the model reads from a confirmation is only shown; the
traveler keeps it. A code or a time that does not stand in the pasted text is dropped. Booking codes never go into a prompt.
A search asks twice (`Finds.qml`): `nearby_last` gives the remembered answer at once, `nearby` the fresh one. An old answer always says
how old it is, and opening hours are worked out from the clock there, never remembered as "open".
Places in an answer (`services/mentions.py`): the agent gives the places it looked up, and only those the answer names are kept with it.
`Here.qml` `names` holds the pins while a conversation owns the map; any other view takes the map back.
Costs live in the trip too (`services/spending.py`, `pages/Spending.qml`). A typed line is read here, without a model. The dollars are fixed when
a cost is written down; only a new amount or currency asks for a new rate.
The search in Ctrl+K (`services/recall.py`) reads what the pages show anyway, with or without the engine. It never asks a model or the internet,
because it runs while someone types. A new kind of saved thing gets a line in `_rows` there and a name in `kinds` in `pages/Palette.qml`.
A journal note is written before anything is looked up (`services/journal.py`); its weather follows. What is being typed is kept as `draft` in the
window's own settings file until it is saved.
Text size: Qt takes its scale once, before the first window (`use_size` in `desktop/app.py`). Changing it ends the event loop with `AGAIN` and starts the
program again. The smallest window is written in `Main.qml` and in `SMALLEST`; a test compares them.
Why map first: `docs/CHANGES_4.0.0.md`.

`Journal.qml` has a map of its own: it shows the day being read (`day`, which follows scrolling unless a line was chosen by hand, `held`).
`draw()` puts that day's stops, notes and trail on the map; the trail comes from the `day_trail` action, one day at a time.

`Toolkit.qml`: a tool is a `Tool { key: … }` in the work panel and a row in `tools`, whose `now` line says the one fact people come for.
Tools with a spot in the world (`mapped`) share one map. Phrases live in `services/phrases.py`; their sounds are files, so they play while NineS is off.

## Adding something
1. An `@action("name")` in `services/desk.py` that returns plain data; raise `DeskError("plain words")` for a problem.
2. `Api.call("name", {…}, data => …)` in a page under `desktop/qml/pages/`.
3. Colors, sizes and speeds come from `Theme`; building blocks from `desktop/qml/NineS/` (list new ones in `qmldir`).
   Never name a property `on…`: QML takes it for a signal handler. And never write `Thing { hub: hub }`: it binds to itself.
4. `python tools/desk_access.py <home>` (with `.venv-desk`) goes through every page with the Tab key and lists what a keyboard or
   screen reader cannot reach, and colors that are too pale. It should say "0 things to fix".
5. `python tools/desk_shots.py <home> <folder>` (with `.venv-desk`) photographs every page and prints Qt's complaints.

## Maps
Tiles come from OpenStreetMap under its tile rules: only what is in view, kept on disk as the server says (`data/map_cache`,
at most 256 MB), an honest program name, the credit always visible. `NINES_TILE_URL` points at another server
(`{z}/{x}/{y}`), `NINES_NO_TILES=1` turns the pictures off.

## A plan changed by hand
A trip's plan is one text, written by the model and read by `services/shapes.py` (`plan_parts`). Since 5.5.0 the traveler can put a
place in, move one or take one out: `services/plan_edit.py` changes only the lines concerned, never asks a model, and says so when a
place or day is gone. `trip_put`, `trip_move` and `trip_out` keep the plan before the change for one Undo, which is refused when the
plan has changed since. The plan before the last rewrite ("Earlier plan") is a different thing and is not touched. `PutIn.qml` is the
one question "which day, and when", used by Trips, a search and the kept places.

## The iPhone page is not the desktop
`web/templates/app.html` (served at `/app`) is a page on the phone's home screen, reachable from the internet behind the private link. It never gets the
desktop's actions. `services/phone.py` holds the only six things it may do; a new one goes there, with a test in `tests/unit/test_v530_phone.py` that
says what it must not show. `web/static/app-worker.js` keeps the empty page on the phone: with a signal the page always comes from NineS.

## How a trip went (5.6.0)
`trip_story` (`services/story.py`) counts and quotes what is saved, day by day and by the clock at the place; no model is asked. `Story.qml` shows it inside
`Trips.qml` ("So far", "How it went"), and `Trips.qml` puts the picked day's way on the map. `desktop/book.py` turns the same answer into a PDF: `page()` is the text
(everything typed by hand goes through `_e`), `chart()` draws the map on its own `MapView`, always light, and waits at most six seconds for map pictures, `write()` gives the file its
name only when it is whole. Booking codes and notes are not in `trip_story`, so they cannot end up in a booklet.

What a phone may ask is in `docs/PHONE_API.md`.
