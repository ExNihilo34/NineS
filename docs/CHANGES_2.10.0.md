# NineS 2.10.0 (2026-12-20): the NineS app for the iPhone home screen

## In short
- New `/app` page: an installable home-screen app (web app) with three tabs: Here, Trips and Status.
- `/tracker` gets an **iPhone app** button and a one-line explainer at the top.
- New `/api/app/summary` (needs the private link): the place name NineS last heard and the saved trips. Place names and dates only, never coordinates or an address.
- Home-screen icons drawn by `tools/make_app_icon.py` (standard library only).

## What changed, file by file
- `web/templates/app.html`: the app. Bottom tab bar, safe-area aware, dark and light, "Add to Home Screen" steps shown in Safari on an iPhone until dismissed, toast messages, remembers the link and the last tab, "Forget this link on this phone".
- `web/server.py`: `/app`, `/app/manifest.webmanifest` (no `start_url`, so the phone keeps the address it was added from), `/app/icon-180.png`, `/app/icon-512.png`, `/api/app/summary`, `build_app_summary()`.
- `web/static/icon-180.png`, `icon-512.png`, `tools/make_app_icon.py`.
- `bot.py`: iPhone app button and line in `/tracker`.
- `tests/unit/test_v2100_app.py`: page, manifest, icons, summary privacy, the button.

## Iteration log entry
- Goal: give NineS a real app on the iPhone, without an Apple developer account or a Mac build.
- Did: `/app` home-screen app with Here, Trips and Status; summary endpoint; icons; `/tracker` button.
- Look upgrade: app icon, bottom tab bar, gradient "Here" card, toasts.
- Ease-of-use upgrade: one icon instead of two links; check-in and briefing in one tap; trips visible on the phone for the first time.
- Tests: see the release run.
- Next ideas: add a trip note from the app; a "last briefing" card on Here; light-mode screenshot for the README.
