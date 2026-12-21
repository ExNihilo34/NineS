# NineS 2.7.0 (2026-12-20): a status page for your phone

## In short
- **Ease of use: a status page.** `/tracker` has a second button, *Status page*. It opens `/status` in the browser: is NineS OK, without opening Discord. It checks again every minute and when you come back to the tab, and says in plain words when the PC cannot be reached.
- **Look: a traffic light and a line per check**, light and dark, the same style as the location page, with the last 7 days underneath.
- **Private by design.** The page itself holds nothing secret; the link's token is sent in a header, never in an address. Without the token `/health` still answers only `{"ok": true}`. No position is ever sent to the page.
- Checked in a real browser at phone size, both pages (status and location), no console errors.

## What changed, file by file
- `web/templates/status.html`: new.
- `web/server.py`: `/status`, and `/health` (with the token) now carries `checkup` and `week`; `plain_text()`.
- `run.py`: passes the check-up to the server. `bot.py`: the button and one sentence in `/tracker`.
- `tests/unit/test_v270_status_page.py`: 7 tests.

## Iteration log entry
- Goal: answer "is NineS OK?" from the phone in one tap.
- Did: /status page fed by the same check-up as /health.
- Look upgrade: traffic-light status page.
- Ease-of-use upgrade: Status page button under /tracker; auto refresh.
- Tests: 666 passed. Browser check at 375x812: OK.
