# NineS: progress

**Current version:** 3.2.0 (run 3). Updated every run. History: `ITERATION_LOG.md`; notes: `docs/CHANGES_*.md`.

## The plan
Run 1: a native desktop program in front of the tested engine. Later runs: look at every screen with fresh eyes, pick what
matters most, build, test, commit. Judged on: design, correctness, reliability, code quality, speed, clarity, looks, ease of use.

## What earlier builds taught
- **Worked:** the installer with rollback, the check-up card, counters without private data, one repository, all text from Oracle.
- **Broke or was weak:** two diverged code lines before 2.0, weather look-ups failing in bursts, a noisy log, 40 abilities
  hidden behind typed commands (a week with none used).
- **Never finished:** a second weather source, "last briefing" (done in 3.0.0), trip notes from an app (done in 3.0.0), photo
  moments on demand, README pictures. One shared database connection was looked at and dropped: opening one costs
  about 1 ms, and sharing one between tasks risks mixed transactions.

## Roles (from the Syndicate's roster)
Coordinator and Planner (order of work), Product Designer and Creative Director (screens, theme), Producer and Integrator
(code), Inspector and Tester (tests, pictures of every page), Auditor (link, keys, private data), Systems Administrator
(install), Researcher and Librarian (sources below), Policy Writer (texts), Improvement Lead (next ideas). One person plays them all.

## Sources used
- OpenStreetMap tile rules: operations.osmfoundation.org/policies/tiles (User-Agent, caching, credit, no bulk download).
- Qt for Python and Qt Quick documentation: doc.qt.io/qtforpython-6, doc.qt.io/qt-6.
- Photon (komoot) reverse search by kind of place: github.com/komoot/photon.

## Runs
| Run | Version | What | Tests |
| --- | --- | --- | --- |
| 1 | 3.0.0 | native desktop program, desk link, map, places fallback | 736 passed |
| 2 | 3.1.0 | frosted glass, readable opening hours, chat without instructions, window driver | 758 passed |
| 3 | 3.2.0 | Looking back (miles, hours, places, records), trail playback, false GPS jumps removed | 771 passed |

## Open problems
- The Qt tests run on the PC, not on GitHub's checks (no Qt there); they are skipped where PySide6 is missing.
- Free OpenStreetMap place servers are often overloaded; Photon covers plain searches, not filtered ones.
- `/itinerary save` (a Discord thread) has no button in the window yet.

## Next ideas
Real blur behind glass, a denser small-window layout, readable opening hours, a QR code for the phone link, photo moments,
a second weather source, statistics about places and time, pictures in the README.
