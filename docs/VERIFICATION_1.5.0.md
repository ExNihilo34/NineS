# NineS 1.5.0 - verification

Checked on Linux (Python 3.13, a fresh virtual environment from `requirements.txt` plus pytest), `DRY_RUN=1`,
`TRIUMVIRATE_SANDBOX=1`, on 2026-11-25.

- Suite (`tests` + `evals/heldout`): **281 passed, 4 failed**. The live 1.4.0 code in the same setup: 256 passed,
  the same 4 failed. So the 25 new tests pass and nothing else changed. The 4:
  - `test_r5_startup_errors_are_traceback_logged_with_a_timestamp` and `test_r1_runtime_exception_returns_nonzero...`
    (expect `logs/nines.log` after a failed start in a temp folder); the 1.4.0 notes record the same two failing
    on Owner's PC.
  - `test_asking_about_tomorrow_in_chat_sends_both_days` and `test_ordinary_chat_on_the_trip_sends_only_todays_section`
    (a test trip of 13 to 19 November; they fail on 1.4.0 too, on today's date).
- `debug_session.py` in a scratch copy without `.env`: 50 of 51 pass, as for 1.4.0; the one failure is "Config
  load" (needs the real `.env`). In one of four runs the Phase 7 memory-summary check failed as well; it is the
  check the 1.4.0 notes already call timing-dependent, and it passes in the others.
- New tests (`tests/unit/test_v150_meeting_room.py`, 18): hash pin of `partners.py`; no seat in tests without an
  explicit folder, and with `NINES_MEETING_ROOM=0`; the desk holds only facts about NineS; a full round on a real
  event loop in a thread (answer posted in #meeting_room, counted as peer talk, desk published); the background
  tick; no model, no budget, a failing model (counted, never raises); fallback to #nines; a proposal goes to
  Owner and changes nothing; no deadlock on the loop's own thread; the background task stops with the bot; the
  bot finds #meeting_room by name, posts without pings, returns False without the channel or permission;
  `/meeting` text.
- Installer (`tests/unit/test_v150_installer.py`, 7): on a stand-in `C:\AI Agent` folder: check, zipped
  backup of CURRENT and CHANGELOG.md, CURRENT switched, heartbeat wait (an old or 1.4.0 heartbeat is not a
  healthy start), rollback, a damaged new folder or an unexpected CURRENT changes nothing, `.env` never touched.
  The `.bat` files themselves were only read, never run on Windows.
- After the run no test wrote to a real `C:\AI Agent\fleet` folder (the room's tests use temp folders only).
- Not done: not started on Owner's PC before delivery; no run against the real Claude API (the stand-in model
  reports usage the way the real backend does); posting to Discord was tested with stand-in channels.
