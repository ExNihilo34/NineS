# NineS 2.5.0 (2026-12-20): NineS keeps its own numbers

## In short
- **NineS counts what happens.** Location points per device, commands used and failed, questions answered and how long each took, failed weather lookups and restarts, per day, kept five weeks in `data/metrics.json`. Counts only: no text, no place, no position.
- **Look: a "Last 7 days" field on `/health`** with a tiny bar chart of location points per day.
- **Ease of use: one glance tells you if a command has been failing** or answers have been slow, without reading logs. In #break_room the phone's numbers are left out.
- **Evidence for the next version.** `tools/iteration_brief.py <home>` prints the numbers plus the log's warnings and errors grouped by cause, and what they point to. It reads only.

## What changed, file by file
- `services/metrics.py`: new (off until `enable()`, so tests and dry runs write nothing).
- `bot.py`, `web/server.py`, `services/weather_currency.py`, `run.py`: one counting line each.
- `tools/iteration_brief.py`: new.
- `tests/unit/test_v250_numbers.py`: 9 tests.

## Iteration log entry
- Goal: future iterations should start from evidence, not guesses.
- Did: daily counters, a week summary on `/health`, the iteration brief tool.
- Look upgrade: bar chart of location points per day on the check-up card.
- Ease-of-use upgrade: failing commands and slow answers show up on `/health`.
- Tests: 652 passed.
