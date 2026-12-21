# NineS 1.6.2 (2026-12-11, built by Claude in the project thread, quality pass)

Built on NineS 1.6.1 (which was staged on 2026-12-09 and adds the shared #break_room rules revision 4 to
1.6.0). Nothing NineS says or does for the owner changes. Four fixes under the hood, each from something seen in
the live log or the code:

1. **Weather lookups.** The live log holds 227 lines `Weather lookup failed: ` with nothing after the colon
   (209 in November, 18 in December so far). Those are timeouts, which carry no text. Now:
   - a request that got no answer (timeout, dropped connection) is tried once more after 0.3 s, with a 5 s
     limit; an error answer such as 503 is not asked for again;
   - every failed lookup logs its reason (`ReadTimeout`, `HTTPStatusError: ... 503 ...`). The same for the
     trip forecast, the two exchange-rate sources and the currency lookup.
   `services/weather_currency.py`.
2. **Background tasks are held until done.** The strategy reflection and the chat summary were started with
   `asyncio.create_task(...)` and no reference kept. Python may drop such a task half-way. They now go through
   `_spawn`, which holds the task until it finishes (as `web/server.py` already did for briefings).
   `services/agent.py`, `services/memory.py`.
3. **Heartbeat.** `heartbeat.py` is now the fleet's shared helper revision 2 (sha256 d3f62182...5348, the
   same bytes as in Key 2.3.2, Claudia 3.3.2 and Zapp 6.2.2): when Windows refuses to swap `health.json` for
   the instant another program reads it, the swap is tried up to 5 times (about half a second in all). The
   live log has one lost beat of that kind (2026-11-25, "Access is denied").
4. **Installer.** `tools/install_v162.py` installs over 1.6.1 or over 1.6.0 and goes back to whichever ran
   before. `Install_NineS_v1.6.2.bat` (INSTALL) and `Rollback_NineS_v1.6.2.bat` (ROLLBACK) in
   `C:\AI Agent\_staging\quality_upgrade_2026-12-11\` end with exit code 0 only on success, so Tank's release
   lane can run them hands-free; a second run changes nothing.

Also: a one-time "what's new" note for 1.6.2 in #nines (`WHATS_NEW` in bot.py).

Not changed: no setting, .env, trips, journal, memory or logs; the three shared files
(`services/roundtable.py`, `services/fleet_budget.py`, `services/partners.py`) are byte-for-byte those of 1.6.1.
Looked at and left alone: the two `CancelledError` tracebacks from the web server (2026-10-28, 2026-11-14)
are shutdown noise during a restart; the 283 "Proactive updates ... failed" lines are from October only
(missing time-zone data, fixed long ago).

Tests (tests + evals, DRY_RUN=1, cloud build on Python 3.13, time zone America/Los_Angeles):
597 passed, 2 failed. The same 2 fail on untouched copies of 1.6.0 and 1.6.1
(test_r5_startup_errors_are_traceback_logged_with_a_timestamp and
test_r1_runtime_exception_returns_nonzero_and_keeps_traceback_out_of_console_secrets): they are not new.
Looked into on 2026-12-11: both are quirks of the test set-up, not faults in NineS. The tests change folder
before they note where the code is, so the `python -m nines.run` they start cannot find the code at all.
Run by hand from an empty folder, that entry point does what the tests ask: exit code 1 and the traceback,
with a timestamp, in `logs/nines.log`. (test_r5 passes when the code folder is on PYTHONPATH.) The test files
were left as they are.
Not run on the PC before release: the installer checks that every file compiles on the PC's Python and
watches the new version's heartbeat, and goes back by itself if 1.6.2 does not report in.
