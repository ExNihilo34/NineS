# NineS 2.8.0 (2026-12-20): an easier /help

## In short
- **Look: `/help` is one short "start here" card** with four buttons that turn the page in place. Before, it posted three long cards at once.
- **Ease of use: `/help find:<word>`** lists the commands whose name or description has the word (name matches first), and says to just ask in plain words when nothing matches.
- The buttons answer only the owner, and switch themselves off after 15 minutes.
- `/help` now answers in plain words if it ever fails (it was not wrapped before).

## What changed, file by file
- `bot.py`: `HELP_START`, `HelpView`, `help_start_embed()`, `command_index()`, `help_search_embed()`, the `/help` command.
- `tests/unit/test_v280_help.py`: 5 tests (the card names only commands that exist).

## Iteration log entry
- Goal: the first thing a person sees when they ask for help should be short.
- Did: start card, page buttons, command search.
- Look upgrade: one card with buttons instead of three walls of text.
- Ease-of-use upgrade: /help find:<word>.
- Tests: 671 passed.
