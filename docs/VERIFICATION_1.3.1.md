# NineS 1.3.1 - verification

- Shared module: `services/roundtable.py` revision 2, sha256
  `aa0bd1901ef8eebefba16c0db9cd632d64ad7516f218c72249c48f81880aa5a3` (pinned by
  `tests/unit/test_v131_meowth_peer.py`).
- Suite (Linux, Python 3.13, clean venv, `DRY_RUN=1`, `TRIUMVIRATE_SANDBOX=1`, network blocked):
  tests + evals/heldout: 240 passed, 0 failed.
- Differential check against revision 1 (sha256 `075986de...2cd52109`), as Zapp, NineS and Key with the
  three-agent peer list, 5 authors (Owner, the three bots, an unknown user): 748,290 decisions from random
  messages built from names, everyone words, count phrases, commands, mentions and punctuation. Differences
  outside messages containing "all three", "all four" or "!orders": 0.
- `debug_session.py` Phase 8 (Meowth peer, `!orders`, "all three" call-out): all PASS in a scratch copy.
- Not run here: `setup_and_test.bat` on the PC (Windows / Python 3.15). Claudia restarts and watches the
  heartbeat on `!deploy`.
