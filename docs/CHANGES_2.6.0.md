# NineS 2.6.0 (2026-12-20): catch up on what you missed, and a calmer log

## In short
- **Ease of use: `/whatsnew`.** What changed in the running version, any earlier version by number, and a list of the others. After an update that jumps several versions, NineS posts one short list of everything in between (before, only the newest note was ever shown).
- **Look: the note is a card** with the headline as its title and the other versions listed underneath.
- **A calmer, more honest log** (found with 2.5.0's iteration brief): a dropped Discord connection was logged as an ERROR with a long traceback 34 times in two weeks although it reconnects by itself; it is now one WARNING line and a counter on `/health`. "Saved trips brought to the 1.6.0 form" was written at every start; now only when it really happens.

## What changed, file by file
- `services/whatsnew.py`: new helpers (version order, headline, skipped versions).
- `bot.py`: catch-up post, `whats_new_embed()`, `/whatsnew`, help line.
- `run.py`: `_CalmReconnects` log filter; honest trips line. `services/trip.py`: `last_migration_changed`.
- `services/metrics.py`: `reconnects`.
- `tests/unit/test_v260_catch_up.py`: 7 tests.

## Iteration log entry
- Goal: act on the first iteration brief (log noise), and make sure a multi-version update is not missed.
- Did: /whatsnew, catch-up list, reconnects as one counted warning, honest start-up line.
- Look upgrade: what's-new as a card.
- Ease-of-use upgrade: /whatsnew for any version; automatic catch-up list.
- Tests: 659 passed.
