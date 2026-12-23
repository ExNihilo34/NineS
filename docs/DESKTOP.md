# The NineS desktop program

**Open it:** double-click **NineS** in the NineS folder (or *Settings > This window > Add shortcut* to have it on the desktop).
**First time on a PC:** `.venv\Scripts\python.exe <version folder>\tools\install_nines.py desktop <NineS folder>` (about 250 MB).

| Keys | |
| --- | --- |
| Ctrl+K | find a page or an action, or ask |
| Ctrl+1 … Ctrl+9 | the pages |
| Ctrl+N | what NineS told you by itself |
| F5 | refresh |
| Enter / Shift+Enter | send / new line in the chat |
| Ctrl+V in the chat | paste a picture |

## How it works
The window (`desktop/`, Qt Quick) never touches NineS's data. It asks the running NineS over the *desk link*
(`services/desk.py`), which listens on 127.0.0.1 only. NineS makes a new key at each start and leaves it in
`data/desk_link.json`; requests without it, from a web page, or under another host name are refused. While NineS is off
the window reads the saved data (read only).

## Adding something
1. An `@action("name")` in `services/desk.py` that returns plain data; raise `DeskError("plain words")` for a problem.
2. `Api.call("name", {…}, data => …)` in a page under `desktop/qml/pages/`.
3. Colors, sizes and speeds come from `Theme`; building blocks from `desktop/qml/NineS/` (list new ones in `qmldir`).
   Never name a property `on…`: QML takes it for a signal handler.
4. `python tools/desk_access.py <home>` (with `.venv-desk`) goes through every page with the Tab key and lists what a keyboard or
   screen reader cannot reach, and colors that are too pale. It should say "0 things to fix".
5. `python tools/desk_shots.py <home> <folder>` (with `.venv-desk`) photographs every page and prints Qt's complaints.

## Maps
Tiles come from OpenStreetMap under its tile rules: only what is in view, kept on disk as the server says (`data/map_cache`,
at most 256 MB), an honest program name, the credit always visible. `NINES_TILE_URL` points at another server
(`{z}/{x}/{y}`), `NINES_NO_TILES=1` turns the pictures off.
