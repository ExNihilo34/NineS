## In short
Found in the final review: the list of checksums that comes with a release was wrong for two files.

## What it was like
`docs/RELEASE_MANIFEST.json` was written on a PC where `services/fleet_gate.py` and `services/updates.py` had Windows line ends. Git gives them out with plain line ends. In a fresh copy the release could therefore not be laid out: `tools/make_release.py` stopped, as it should.

## What changed, file by file
- `services/fleet_gate.py`, `services/updates.py`: plain line ends, as everywhere else. Not one word of code is different.
- `tools/make_release.py`: names such files and stops, before a wrong list is written.

## Checked
- A fresh clone of the commit: the list matches and the version folder is laid out.
- Invented data from 3.15.2 opened with this version, then with 3.15.2 again, then with this one: every trip, plan, note and chat is there, and what the new version added is kept.
- 1 new test.
- 1096 passed.

## Iteration log entry
- Goal: the release can be built from a fresh copy.
- Tests: 1096 passed.
