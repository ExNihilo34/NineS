# NineS 2.0.0 (2026-12-20): one NineS again

Until now there were two NineS programs that had drifted apart: the copy published on GitHub (1.6.0 with
names and addresses removed, plus a round of fixes that never reached the author's PC) and the copy running
on the author's PC (1.6.2, with fixes that never reached GitHub). 2.0.0 merges them. From here on the GitHub
repository is the one source, and the PC runs exactly what is published plus a small private overlay.

## In short
- **One program.** The fixes made on GitHub after 1.6.0 (safer start-up, blank numbers in `.env`, map links, the hidden `/docs` pages, restart scripts that stop only NineS) and the 1.6.1 and 1.6.2 fixes from the author's PC (the `news` command word in #break_room, weather retries, held background tasks, the sturdier heartbeat) are now in the same code.
- **One installer for every version.** `tools/install_nines.py` replaces the per-version installers. `upgrade` checks the new folder, zips a backup, switches over, restarts, waits for the heartbeat and goes back by itself if the new version stays silent. `status` says what runs now.
- **Look: a new location page.** The page your phone opens from `/tracker` was redrawn: light and dark to match the phone, bigger buttons, plain wording instead of "telemetry", and a live "Last sent 12 seconds ago" line.
- **Ease of use: the page picks up where you left off.** If live tracking was on the last time, it starts again by itself when you reopen the page. Problems are explained in plain words (location permission off, link out of date, no GPS fix).
- **One place for the version number.** The `VERSION` file; everything else reads it.
- **Your name, your setting.** `OWNER_NAME` in `.env` is what NineS calls you in the meeting room (default "Owner"). The code holds no personal names.

## What changed, file by file
- `nines/__init__.py`: `RUNTIME_VERSION` is read from `VERSION`; new `owner_name()`.
- `services/meeting.py`: `voice()` builds NineS's meeting-room voice with `owner_name()`.
- `tools/install_nines.py` (new), `tools/make_release.py` (new: manifest, version folder, release zip).
  Removed: `tools/install_v160.py` and its tests (the 1.6.1 and 1.6.2 installers were never published).
- `windows/service_loop.ps1`: the loop that reads `CURRENT` and prepares a version folder (the author's PC
  already ran this; the published loop only ran its own folder). `windows/restart_nines.ps1`: `-Full`.
- `web/templates/tracker.html`: redrawn; same requests to the server as before.
- Merged from 1.6.1 / 1.6.2: `bot.py` (what's-new notes), `heartbeat.py` (revision 2), `services/agent.py`,
  `services/memory.py` (`_spawn`), `services/roundtable.py` (revision 4, public copy),
  `services/weather_currency.py` (retry once, reasons in the log), `tests/unit/test_v162_fixes.py`.

## The private overlay
`<home>\overlay\` may hold files that replace files of a release at install time (same relative paths). The
author keeps the fleet's own byte-identical `services/roundtable.py` and `services/partners.py` there, because
every agent on that PC must run the same bytes of those two. The overlay never adds files and never holds keys.

## Tests
608 passed (tests + evals/heldout, DRY_RUN=1, Windows, Python 3.15): the 597 of the published line, the 1.6.2
fixes, and 12 new installer tests in `tests/unit/test_v200_installer.py`, minus the removed 1.6.0 installer tests.

## Iteration log entry
- Goal: stop maintaining two diverged copies (GitHub 1.6.0+fixes, PC 1.6.2); make releases cheap.
- Did: three-way merge of both lines; version-free installer with automatic rollback; `VERSION` file; `OWNER_NAME`; private overlay for the fleet's shared files.
- Look upgrade: redrawn `/tracker` page (light/dark, larger buttons, plain wording, "Last sent" line).
- Ease-of-use upgrade: live tracking resumes by itself; plain-word error notices; `install_nines.py upgrade` and `status`.
- Tests: 608 passed.
