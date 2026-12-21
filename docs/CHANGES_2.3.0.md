# NineS 2.3.0 (2026-12-20): NineS notices when the phone goes quiet

## In short
- **Quiet-phone heads-up.** When the phone has sent no location for 48 hours, NineS says so once in its channel, with the time of the last point and what to check (the location app must be allowed to use the location "Always"). When points arrive again it says that once, too. Only in the daytime (9:00 to 21:00 local), only for phones that report by themselves (not after a manual check-in), and a restart never repeats the note.
- **Look: `/settings view` as one card.** Settings are grouped (Searches, Briefings, Notes I send by myself, Thinking) instead of one long list.
- **Ease of use: the name to type is on the card.** Each setting shows its exact name for `/settings set`, and every setting now shows its real default instead of the word "default".
- **New setting `phone_quiet_hours`.** Hours of silence before the heads-up (default 48, `0` or `off` = never).

## What changed, file by file
- `services/updates.py`: `_phone_quiet_check()`, `AUTOMATIC_SOURCES`, `_span()`.
- `services/live_config.py`: the `phone_quiet_hours` setting (new kind "hours"), `SECTIONS`, `sections()`.
- `bot.py`: `settings_embed()`; more defaults in `/settings view`.
- `tests/unit/test_v230_quiet_phone.py`: 10 tests.

## Why
After a phone change in December the new phone sent only a few points a day and nobody could tell whether background tracking worked. NineS can see that itself.

## Iteration log entry
- Goal: NineS should notice a broken phone link itself instead of the owner finding out on a trip.
- Did: quiet-phone heads-up (once, daytime, automatic sources only) and a "back again" note; setting `phone_quiet_hours`.
- Look upgrade: `/settings view` as a grouped card.
- Ease-of-use upgrade: setting names and real defaults shown on the card; `off` accepted for the new setting.
- Tests: 636 passed.
