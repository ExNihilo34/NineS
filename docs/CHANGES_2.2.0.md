# NineS 2.2.0 (2026-12-20): lighter on its feet

## In short
- **Less wasted work on every location point.** OwnTracks only wants `[]` as its answer, but each of its background points still fetched the weather and the exchange rate and threw them away. Those lookups now happen only for the location page, which shows them.
- **A pause after a failed weather lookup.** When the weather service does not answer, NineS waits two minutes before asking again for the same spot, and shows a reading up to an hour old in the meantime. Before, every request during an outage waited out the full timeout again.
- **Look: `/tracker` rewritten.** Plain words, the easiest way first, no "telemetry" or "webhook".
- **Ease of use: a button opens the location page.** No more tapping a long link inside a paragraph.
- **A quieter log.** The two warnings about voice calls that discord.py prints at every start (NineS never uses voice) are kept out of `logs/nines.log`.

## What changed, file by file
- `web/server.py`: weather and country lookups skipped for `_type: location` points.
- `services/weather_currency.py`: `WEATHER_FAILURE_PAUSE_SECONDS`, `_weather_failed_at`, stale-but-recent fallback.
- `bot.py`: `tracker_message()`, a link button on `/tracker`.
- `run.py`: `_DropKnownNoise` log filter.
- `tests/unit/test_v220_less_work.py`: 8 tests.

## Why
The live log of the author's PC held 18 "Weather lookup failed" lines in December, nearly all from background points whose weather nobody was going to see.

## Iteration log entry
- Goal: stop doing work nobody sees; make connecting a phone obvious.
- Did: no weather/rate lookups for OwnTracks points; two-minute pause after a failed weather lookup; voice warnings filtered from the log.
- Look upgrade: `/tracker` message rewritten in plain words.
- Ease-of-use upgrade: button that opens the location page.
- Tests: 626 passed.
