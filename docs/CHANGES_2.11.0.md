# NineS 2.11.0 (2026-12-20): Oracle writes NineS's words, and the phone's photos join the digests

## In short
- New writer: `LLM_PROVIDER=oracle` sends every model call (chat, briefs, digests, reflections, proposals, #break_room, the meeting room) to Oracle, the owner's AI app on another computer at home. NineS opens and watches an SSH tunnel to Oracle's model server, uses the model Oracle already has loaded (so it never throws out the owner's model), keeps requests inside Oracle's 16K window, and turns thinking off.
- Web questions: Oracle has no web search here, so NineS looks the question up (key-free DuckDuckGo results page, `services/websearch.py`) and hands the results to Oracle; the answer lists what was looked up.
- Phone photos and videos: the phone's camera roll reaches the Photos library on the Oracle computer through iCloud. NineS reads that library's index over SSH (only the phone's own camera; no screenshots, saved or received images), ties every shot to a place (its own GPS tag named by NineS's trail, or the trail point at that time) and groups shots into moments.
- Oracle looks at the best shot of the biggest moments and writes one line about it (kept in `data/photo_captions.json`, so each photo is looked at once). The digest prompt gets the moments; the digest post carries up to four preview pictures.
- A day with photos but no stops or notes now gets a digest too.
- While Oracle can't be reached, `ORACLE_FALLBACK` (Claude by default) answers, and `/health` says so.

## What changed, file by file
- `services/oracle.py` (new): `OracleLink` (SSH commands, the tunnel, the server key kept in memory only, reuse of a tunnel left by an earlier run) and `OracleBackend` (model choice, context fitting, web results, fallback, $0 usage notes, `describe_image`, `status_line`).
- `services/websearch.py` (new): key-free web lookup.
- `services/phone_photos.py` (new): reading the Photos index, placing shots, moments, descriptions, preview pictures.
- `services/llm.py`: `make_backend` knows `oracle`.
- `services/fleet_gate.py`: `oracle/` models cost $0.
- `services/updates.py`: photos in `build_digest` (and in place digests, only shots at that place), preview pictures in `post_digest`.
- `bot.py`: `announce(text, files=...)`; "Oracle and phone photos" on `/health`.
- `run.py`, `config.py`, `services/agent.py`, `.env.example`: the new settings (`ORACLE_SSH`, `ORACLE_MODEL`, `ORACLE_FALLBACK`, `ORACLE_LOCAL_PORT`, `PHONE_PHOTOS`, `PHOTOS_SSH`, `PHOTOS_LIBRARY`).
- `tests/unit/test_v2110_oracle_photos.py` (new): 19 tests.

## Iteration log entry
- Goal: the owner asked for two things: all of NineS's words from Oracle on the Mac mini, and digests enriched by the photos and videos taken with the phone, tied to time and place.
- Did: Oracle backend over an SSH tunnel with web lookups and a stand-in; phone photos from the Photos library, placed by GPS and NineS's trail, described by Oracle.
- Look upgrade: digests now arrive with a few of the day's own photos and a 📸 line; `/health` has an "Oracle and phone photos" section.
- Ease-of-use upgrade: nothing to do on the phone: photos flow in through iCloud, and Oracle needs no new app or account.
- Tests: see the release run.
- Next ideas: a `/photos` command (the moments of a day on request); photo moments on the app's Here tab; let Oracle look at a short video clip, not only its first frame.
