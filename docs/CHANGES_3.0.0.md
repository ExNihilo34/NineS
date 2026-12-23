# NineS 3.0.0: a program of its own

## In short
- **New: a native desktop program** (Qt Quick, no browser engine): Today, Ask, Map, Nearby, Trips, Journal, Toolkit, How NineS is, Settings. Everything the Discord commands do for the traveler can be done there with a click.
- **New: a map of your trail**, drawn by NineS from OpenStreetMap tiles in its own dark and light colors, with stops, cities, miles and a fly-to.
- **New: the desk link**, a second small server inside NineS that only this computer can reach, with a new key at every start. The public phone server is unchanged and has none of it.
- **Works while NineS is off:** the window shows the saved places, journal, trips and chat (read only) and can start NineS.
- **Look:** one theme for everything (deep navy or clean light, blue to violet accents, the compass mark), following Windows, with a title bar in the same color, own weather pictures, a command palette (Ctrl+K), and motion that can be turned off.
- **Fixed: place searches when the free map servers are down.** A slow server gets company after 2.5 seconds instead of blocking for 8, and when all Overpass servers fail, Photon answers from the same OpenStreetMap data.
- **Fixed:** a setting change that logged a table no longer prints an error in the log; the check-up no longer shows a phone's serial number as its name.

## Why a rebuild
NineS had some 40 abilities that could only be reached by typing Discord commands, and its own counters showed a week with no command at all. The engine (location, trips, journal, places, writing) was sound and tested, so it stays. What was missing was a front door. 3.0.0 splits NineS in two halves:

- **the engine**: the Discord bot, the phone server and the background work, as before; the only one that writes data;
- **the desktop program**: a separate process with its own Python environment (`.venv-desk`), so nothing in it can stop the engine.

## What changed, file by file
- `services/desk.py` (new): 50 requests as plain data (`Desk`), and `DeskLink`, the server on 127.0.0.1 (`DESK_PORT`, 8767, or the next free number). It writes `data/desk_link.json` (port and key) at start and removes it at the end. Every request needs the key, and anything with an `Origin` header or another host name is refused, so no web page can use it.
- `services/shapes.py` (new): the trail, stops and visited cities as plain data; used by both halves.
- `desktop/` (new): `app.py` (window, files, clipboard, sound), `link.py` (requests), `saved.py` (read-only answers while NineS is off), `mapview.py` (the map), `richtext.py` (NineS's text, always escaped), `native.py` (Windows), `qml/` (theme, 27 building blocks, pages), `assets/`.
- `windows/open_nines.pyw` (new): what the shortcut starts. It follows `CURRENT`, so it survives every update.
- `tools/install_nines.py desktop <home>` (new): makes `.venv-desk` and the shortcut. `tools/desk_shots.py` photographs every page for checking; `tools/make_desktop_art.py` draws the icon and glows.
- `services/location.py`: staggered place servers, Photon fallback. `services/checkup.py`, `run.py`: the two small fixes; `run.py` also starts the desk link.
- Nothing was removed. Saving an itinerary to its own Discord thread (`/itinerary save`) is still done on Discord.

## Checked
Unit tests for the link (key, foreign pages, bad bodies, no secrets in answers), the fallback, the text, the map math, the launcher, and one test that opens the real window on every page in both looks and accepts no complaint from Qt. Every page was looked at as a picture, dark, light and small.

## Iteration log entry
- Goal: a front door. 40 abilities, no use in a week, because everything had to be typed on Discord.
- Did: native desktop program on Qt Quick; desk link (local only, keyed); own map; offline view; Photon fallback for places.
- Look upgrade: a whole visual system, dark and light, from the app icon to the title bar.
- Ease-of-use upgrade: Ctrl+K, one-click everything, Start button when NineS is off.
- Tests: 736 passed.
