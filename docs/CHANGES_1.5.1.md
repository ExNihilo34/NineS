# NineS 1.5.1 - NineS hears Smith

Built by Claude on 2026-11-28 on Owner's request "add smith to #meeting_room and #break_room" and his choice of a
new patch version of each agent for the update that lets the others hear Smith, the fleet's security agent.

1.5.1 = 1.5.0 + the items below. 1.5.0 (NineS's seat in #meeting_room, `CHANGES_1.5.0.md`) was never installed, so
installing 1.5.1 brings both. Nothing about trips, the journal, memory, privacy or NineS's own chat changes.

## What changed
1. `services/roundtable.py` (#break_room): the shared revision 3. Smith is in `AGENTS`, so a `Smith=<bot id>`
   entry on AGENT_PEERS is kept and NineS hears Smith's bot; "all five" joined the everyone words; `fixes` joined
   the command words. sha256 13cf71ac80e91be1a3303a9e97641b08ce72cfce946be6b5408fc4b53ce6870c (public copy).
2. `services/partners.py` (#meeting_room): the shared revision 3. Smith takes the seventh seat; Smith does not
   trade and has no settings in the room. sha256 95904634423077f270a8b5edbc3049523a5ca3d934d6ab9366327ffad37a89f8 (public copy).
3. `tools/install_v151.py` (from 1.5.0's `install_v150.py`) and `tools/smith_peer.py` (new): the installer stops
   before changing anything when Smith's bot is not set up (setup_rooms_smith.bat), adds `Smith=<id>` at the end of
   AGENT_PEERS in the home `.env` (only that line; a zip of `.env` is written first; nothing of it is printed),
   then points CURRENT at 1.5.1. The rollback points CURRENT back and takes Smith off AGENT_PEERS.
   `tools/install_v150.py` stays in the 1.5.0 folder only.
4. `nines/__init__.py`: RUNTIME_VERSION 1.5.1.

## Tests
Same setup as 1.5.0 (tests + evals/heldout; Linux, Python 3.13, DRY_RUN=1): see RELEASE_MANIFEST.json. The same 4
tests fail as on 1.4.0 and 1.5.0 in this setup (Linux time zones and log folders). New:
`tests/unit/test_v151_installer.py` (from test_v150_installer.py, plus Smith), `tests/unit/test_v151_smith_peer.py`,
`tests/unit/test_v151_hears_smith.py`. Pins changed for revision 3: `test_v131_meowth_peer.py`,
`test_v150_meeting_room.py`.

## Install and undo
`Install_NineS_v1.5.1.bat` in C:\AI Agent\NineS (type INSTALL). Undo: `Rollback_NineS_v1.5.1.bat`.
