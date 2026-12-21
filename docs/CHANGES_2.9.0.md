# NineS 2.9.0 (2026-12-20): the redesign, rounded off

## In short
- **Look: the two phone pages are linked.** The location page has a "Is NineS OK? Open the status page" link; the status page links back.
- **Ease of use: the installer warns in plain words.** `ready` and `status` add notes when `.env` lacks something that matters (Discord token, owner id, home location, link token) and when a file other agents share would change without an overlay copy. Only setting NAMES are read; a value is never shown. Notes never stop an install.
- **README** has one section for everything 2.x brought.

## What changed, file by file
- `tools/install_nines.py`: `env_names()`, `ADVICE`, `advice()`.
- `web/templates/tracker.html`: status link.
- `README.md`: the 2.x section.
- `tests/unit/test_v200_installer.py`: 2 more tests.

## Iteration log entry
- Goal: finish the first set of ten: link the pages, make the installer explain itself.
- Did: page links, installer notes, README.
- Look upgrade: linked phone pages.
- Ease-of-use upgrade: plain-word notes before an install.
- Tests: 673 passed.
- Next ideas (for the weekly run, check `tools/iteration_brief.py` first): a second weather source if lookups keep failing; one shared database connection instead of one per call; `/health` button that opens the status page privately; a README screenshot of the two pages.
