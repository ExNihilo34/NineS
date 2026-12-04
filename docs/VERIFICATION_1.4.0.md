# NineS 1.4.0 - verification

Checked on Owner's PC (Windows 11, Python 3.15.0, NineS's own `.venv` plus pytest from a scratch folder),
`DRY_RUN=1`, `TRIUMVIRATE_SANDBOX=1`, on 2026-11-19.

- Shared files: `services/fleet_budget.py` sha256
  `9f17496febeb10bcae9d4a4dbb9cccbc195019ffb4eded47c31d77c69c1e94eb` (same as Meowth 1.3.0 staging and
  Key 2.1.0); `services/roundtable.py` still revision 2, sha256
  `aa0bd1901ef8eebefba16c0db9cd632d64ad7516f218c72249c48f81880aa5a3`. Both pinned by tests.
- Suite (`tests` + `evals/heldout`): **258 passed, 2 failed**. The two failures are locked tests that fail
  the same way on the live 1.3.1 code on this PC (238 passed, 2 failed there), so they are not caused by
  this release and were not touched:
  `tests/acceptance/test_runtime_and_tracker.py::test_r5_startup_errors_are_traceback_logged_with_a_timestamp`
  and `evals/heldout/test_runtime_and_tracker_edges.py::test_r1_runtime_exception_returns_nonzero_and_keeps_traceback_out_of_console_secrets`
  (both expect `logs/nines.log` after a failed start of `python -m nines.run` in a temp folder). 1.3.1 was
  verified on Linux, where they passed. Not investigated here.
- New tests: `tests/unit/test_v140_fleet_budget.py`, 20 tests, all pass: allowed chat is answered and
  counted; fleet cap spent; peer share spent (owner still answered); damaged file; budget that raises;
  owner's lower cap; briefs not counted; failed request counted; #break_room owner / peer / daily
  message; rehearsal folder in dry runs and under pytest; hash pin.
- `debug_session.py` in a scratch copy without `.env`: 50 of 51 pass; the one failure is "Config load"
  (needs the real `.env`), as for 1.3.1 in the same setup. Two Phase 7 memory checks fail in some runs
  and pass in others, for 1.3.1 as well (timing of the background summary); not caused by this release.
- After the full run: `C:\AI Agent\fleet` does not exist (no test wrote to the real budget folder).
- Not done: no independent review round; no run against the real Claude API, so the token counts were
  only checked against objects shaped like Anthropic's `usage`; not started on the PC. Claudia restarts
  and watches the heartbeat on `!deploy`.