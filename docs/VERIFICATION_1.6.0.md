# NineS 1.6.0 - verification

Checked on Linux in fresh virtual environments from `requirements.txt` plus pytest, on Python 3.13 and on
Python 3.15.0b4 (the PC runs 3.15), `DRY_RUN=1`, `TRIUMVIRATE_SANDBOX=1`, on 2026-11-29.

- Suite (`tests` + `evals/heldout`): **569 passed, 2 failed** on both Pythons. The 1.5.0 code in the same setup:
  281 passed, 4 failed. The 2 that still fail are the old ones that expect `logs/nines.log` after a failed start
  in a temp folder (`test_r5_startup_errors_are_traceback_logged_with_a_timestamp`,
  `test_r1_runtime_exception_returns_nonzero...`); the 1.4.0 notes record them failing on Owner's PC too. The
  other 2 that failed for 1.5.0 (a test trip of 13 to 19 November, checked against today's date) pass now,
  because the on-trip check takes the date it is given.
- Moved onto 1.5.1 (what the PC runs since 2026-11-29): `services/roundtable.py` and `services/partners.py` are
  revision 3 byte for byte (sha256 `13cf71ac...870c` and `95904634...89f8` for the public copies, pinned by the tests), and 1.5.1's own
  tests (`test_v151_hears_smith.py`, `test_v151_smith_peer.py`) pass. The 1.5.1 tree was first rebuilt from 1.5.0
  plus the delta copied from the PC and checked against 1.5.1's own file list: all 100 files match.
- `pyflakes` on `bot.py`, `run.py`, `services/` and the new tests: clean, except the unused `datetime` import in
  `services/trip.py` that 1.5.0 already had.
- `debug_session.py` in a scratch copy without `.env`: 50 of 51 pass, as for 1.4.0 and 1.5.0; the one failure
  is "Config load" (needs the real `.env`). About one run in six the Phase 7 memory-summary check fails as well;
  the 1.5.0 code does the same in the same setup, it is timing-dependent and `services/memory.py` is unchanged.

New tests, all offline (a temp database, a temp trips file, a fake model, a fake map, a fake clock):

- `test_v160_trip_store.py`: many trips, ids, the focus trip, trash and restore, notes, countdown marks set
  when a trip is saved inside a milestone, the 30-trip limit, migration of the old one-trip file with its
  backup, unreadable files, a missing file is never created by reading.
- `test_v160_trip_planner.py`: the local gate as a table (Owner's three sentences among the rows, and the
  sentences that must NOT trigger it), the router with a fake model (every intent, bad JSON, missing fields,
  `place_lookup` off), which saved trip a request means, `plan(build=False)`, the daily build limit, the
  no-model texts, and a thread test that the store never deadlocks.
- `test_v160_places.py`: what kind of place a name is (Google and OpenStreetMap sample answers), the resolver's
  cache and labels, search radius by kind of place, the context blocks.
- `test_v160_storage_near.py`: stops, journal notes and visits near a point, on a temp database.
- `test_v160_elsewhere.py`: `ask()` end to end. "Any good spots in wedding?" with the phone in Mitte searches
  around Wedding and sends no "around the user's phone" list; the budget is charged for the router and the
  answer; a follow-up stays on the place; past visits; a place the map does not know; the place report; the
  digest hand-off; `/prep` and phrase lookups are not routed; the #break_room facts carry nothing private.
- `test_v160_updates.py`: one heads-up per milestone, never a repeat (also after a restart), none when the mark
  cannot be saved, daytime only, without a GPS fix, the setting; the digest of a past visit is filed at that
  place and dated then.
- `test_v160_commands.py`: every `/trip` command and the changed commands driven with stand-in interactions;
  a broken command answers instead of hanging; **every slash command, option and help page is checked against
  Discord's limits** (one description over 100 characters makes the whole command sync fail); the what's-new
  note is recorded before it is posted, posted once, never in a test run.
- `test_v160_llm_search_location.py`: the web-search country fix.
- `test_v160_installer.py`: on a stand-in `C:\AI Agent` folder: check, zipped backup, `CURRENT` switched from
  1.4.0, 1.5.0 or 1.5.1, heartbeat wait, rollback to what was running (without the install note it guesses
  nothing and says so), a damaged new folder or an unexpected `CURRENT` changes nothing, `.env` never touched.
  The backup zip holds the old version's program files from its own file list and never `.env`, `data`, `logs`
  or a path outside the old folder; an unreadable file list still installs with the small backup; a second
  install leaves the install note as it was. The same four steps were also run from the release zip itself on a
  stand-in folder, with Python 3.15.
- `test_v160_version_folder_guard.py`: each of the eight `.bat` launchers begins with the version-folder guard
  and runs nothing before it; the guard's lines are plain batch. The batch lines themselves could only be read,
  not run, here (no Windows in the build environment): the guard uses the common
  `for %%I in ("%~dp0.") do set "X=%%~nxI"` way to get the folder's own name, and if it ever failed to match, the
  launcher would simply behave as it did in 1.5.1.

Not checked here, because it needs the real Discord, Google and Anthropic accounts: the live command sync, real
map answers for odd place names, and the wording of real model answers. The installer watches the first start
on the PC (the heartbeat must show 1.6.0 within 3 minutes) and switches back by itself otherwise.
