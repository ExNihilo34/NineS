# NineS: progress

**Current version:** 5.13.0 (run 41). Updated every run. History: `ITERATION_LOG.md`; notes: `docs/CHANGES_*.md`.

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
| 4 | 3.3.0 | Trip timeline with numbered places, web searches in plain words, sourced plugs and voltage, plan to a Discord thread | 783 passed |
| 5 | 3.4.0 | Answers appear while they are written, Stop ends the work, made-up place codes removed | 790 passed |
| 6 | 3.5.0 | Living sky, taxi card with the map's own address, QR code for the phone, stricter learning; restart, photo chat and proposals tried for real | 803 passed |
| 7 | 3.6.0 | Emergency numbers from two agreeing lists, real hospitals first, photo page, nearest places no longer missed | 810 passed |
| 8 | 3.7.0 | Get-ready list per trip, Nearby ideas by the hour, closed places no longer shown as open | 815 passed |
| 9 | 3.8.0 | Message center with a bell, Windows notifications, icon near the clock | 820 passed |
| 10 | 3.9.0 | Next 24 hours as a chart and in plain words (window, chat, briefings); three steps to start | 824 passed |
| 11 | 3.10.0 | Keyboard use on every page, light colors with enough contrast, exchange rate over three months | 828 passed |
| 12 | 3.11.0 | /trip ready on Discord, greeting by the traveler's clock, demo data and README pictures | 831 passed |
| 13 | 3.12.0 | last Today screen shown at once, entrance animation, sound, pasting and saving tested | 834 passed |
| 14 | 3.13.0 | five years of weather records for trips beyond the forecast, new scroll bars, gold in the light look | 844 passed |
| 15 | 3.14.0 | emergency number and address without waiting, also offline; small-window hints | 847 passed |
| 16 | 3.15.0 | journal, stops and trail player on the clock of the place | 854 passed |
| 16 | 3.15.1 | restart loop fixed (found while installing 3.15.0), slow starts explain themselves | 856 passed |
| 16 | 3.15.2 | found on the live screens: connected phone was not recognised, refused photos were called on | 860 passed |
| 17 | 4.0.0 | rebuilt around one map: Here joins Today, Map, Nearby and Ask; one box to find or ask | 866 passed |
| 18 | 4.1.0 | trips on the map: numbered stops, the day's route, preparations beside the days | 868 passed |
| 19 | 4.2.0 | kept places: gold on the map, close by on the first screen, in the plan of a trip | 880 passed |
| 20 | 4.3.0 | the journal day by day with its walk on the map; entries can be changed, taken out and put back | 887 passed |
| 21 | 4.4.0 | the toolkit as a list with live facts; a phrasebook with sound that works offline; hospitals on the map | 893 passed |
| 22 | 4.5.0 | today's plan on the first screen during a trip, stops that tick themselves, the trip as a calendar file | 898 passed |
| 23 | 4.6.0 | bookings in trips: pasted, checked, shown on their day, planned around, in the calendar | 920 passed |
| 24 | 4.7.0 | searches answer at once from the last time, also offline, and say how old they are | 928 passed |
| 25 | 4.8.0 | places in answers: numbered under the answer and on the map, with directions and Keep | 935 passed |
| 26 | 4.9.0 | costs of a trip: one typed line, dollars fixed that day, budget, what is left for each day, table | 973 passed |
| 27 | 5.0.0 | one search over everything the traveler has, in Ctrl+K, with and without the engine | 991 passed |
| 28 | 5.1.0 | journal notes saved at once, drafts kept, a note filed at one of the last stops with one click | 995 passed |
| 29 | 5.2.0 | text and buttons in four sizes for the whole window, smallest height 580 | 1006 passed |
| 30 | 5.3.0 | the iPhone page rebuilt: today's plan, costs, notes, works without a signal | 1019 passed |
| 31 | 5.4.0 | the phrasebook on the iPhone page, readable without a signal | 1021 passed |
| 32 | 5.5.0 | a trip's plan can be changed by hand, with one Undo | 1034 passed |
| 33 | 5.6.0 | How a trip went, day by day on the map, and a booklet (PDF) to keep | 1047 passed |
| 34 | 5.7.0 | Near me on the phone: places around, and the kept places without a signal | 1050 passed |
| 35 | 5.8.0 | The NineS page as a list that shows how things stand, settings in Ctrl+K | 1053 passed |
| 36 | 5.9.0 | Today's plan, costs and the search on Discord; money by its name | 1083 passed |
| 37 | 5.10.0 | The tools offer your bookings and trips; a taxi card in one click | 1088 passed |
| 38 | 5.11.0 | Room for a very wide screen; the map is complete when it lands | 1092 passed |
| 39 | 5.12.0 | Clear from the first minute: empty pages and a NineS that is off explain themselves | 1095 passed |
| 40 | 5.12.1 | Final review: the release can be built from a fresh copy | 1096 passed |
| 41 | 5.13.0 | Connecting a phone: steps and code side by side, private codes hide by themselves | 1097 passed |

## Open problems
- Phone photos (digests since 2.11.0, the Photos page since 3.6.0) stay empty until the owner allows it on the Mac: System
  Settings, General, Sharing, Remote Login, "Allow full disk access for remote users". macOS refuses until then, and only
  the owner can decide that. The page says so in plain words. Tried with invented pictures only, never with the real library.
- The Qt tests run on the PC, not on GitHub's checks (no Qt there); they are skipped where PySide6 is missing.
- Free OpenStreetMap place servers are often overloaded; Photon covers plain searches, not filtered ones.
- About 50 countries have no emergency number in NineS (the two public lists disagree or are incomplete): it says to look it up.
- Saudi Arabia's voltage is left out: the two public tables disagree.

## Next ideas
A second weather source (no failures in the last week, so not urgent), a screen reader tried by a person, a faster
first opening after a restart of the PC (about 7 s cold, 1.3 s after that), "Looking back", the export and photos on
the clock of the place (the journal and the map already are), a photo's spot on the map. For pictures without private data: `tools/demo_home.py`.
