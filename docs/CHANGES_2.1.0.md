# NineS 2.1.0 (2026-12-20): a check-up you can ask for

## In short
- **`/health`: is everything working?** One card, coloured green, amber or red, with a line each for Discord, the AI, the phone's location link ("last heard from iPhone 12 min ago"), the daily notes, the shared chat budget and the latest backup. It makes no AI call, so it is free and instant.
- **Look: a coloured status card.** The check-up is a Discord card whose colour is the verdict, with the version and uptime in the footer.
- **Ease of use: `@NineS !status` in #break_room** answers with the same card (without the phone line, because that channel is shared with the other agents). `!help` still shows the help pages.
- **Which phone sent it.** Every stored location point now keeps the name of the device that sent it (OwnTracks' device name or tracker id), so two phones using the same link can be told apart. Older points simply have no name.

## What changed, file by file
- `services/checkup.py` (new): `build(facts, public=False)` turns plain facts into a verdict and lines; no network, no model.
- `bot.py`: `health_facts()`, `checkup_embed()`, the `/health` command, `!status` / `!health` in the shared channel, a help line.
- `run.py`: hands the web server's status report to the bot as well.
- `services/storage.py`: `location_history.device` column (added to existing databases at start-up), `last_point_info()`.
- `web/server.py`: `device_label()` reads `X-Limit-D`, `device` or `tid`; only letters, digits, space, `-` and `_` are kept.
- `tests/support_v2.py` (new): shared stand-ins for the 2.x tests. `tests/unit/test_v210_health.py`: 10 tests.

## Privacy
The check-up never shows a position, only how long ago the phone was heard from. In #break_room even that line is left out.

## Iteration log entry
- Goal: answer "is NineS OK?" without reading logs; settle the open question of which phone sends the points.
- Did: `/health` card (free, no model call), `!status` in #break_room, device name stored per location point.
- Look upgrade: colour-coded check-up card with version and uptime footer.
- Ease-of-use upgrade: one command instead of the ops script; works from the shared channel too.
- Tests: 618 passed.
