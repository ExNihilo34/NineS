# 🛰️ NineS — Real-Time AI Travel Companion (Windows desktop, Discord and phone GPS)

**NineS** is a native Windows program, a Discord bot and a real-time phone geolocation companion, written in Python and built specifically for an **English-speaking American traveling abroad**. It prepares you before your flight, tracks your live phone location on the ground to give dwell-aware neighborhood briefings, translates foreign menus/signs from photos, logs your journey into an exportable **Travel Log & Journal**, and **autonomously evolves its strategy** as it learns your travel style.

---

## 🖥️ The desktop program

![Here, on a trip: where you are, what is next in today's plan, and one box to find or ask, on a map that stays](docs/pictures/today.jpg)

NineS has its own native window on Windows, dark or light: one map screen for where you are, what is around you, your trail and the conversation (with pictures), trips with a list to get ready, a journal, a travel toolkit, health and settings. It is a real desktop program (Qt), not a browser.

| | | |
| --- | --- | --- |
| ![Cafes nearby, numbered in the list and on the map](docs/pictures/find.jpg) | ![A month of walks](docs/pictures/map.jpg) | ![A trip: every day's stops, numbered on the map](docs/pictures/trips.jpg) |
| ![The journal: a day's stops and notes beside the walk they belong to](docs/pictures/journal.jpg) | ![The places you kept, in gold](docs/pictures/kept.jpg) | ![The phrasebook: every phrase stays, with its sound](docs/pictures/phrases.jpg) |
| ![What a trip costs: one line for each cost, and what is left for each day](docs/pictures/money.jpg) | ![One search over everything of yours: bookings, notes, stops, phrases](docs/pictures/search.jpg) | ![Looking back on a very wide screen, with the map beside it](docs/pictures/wide.jpg) |

<img src="docs/pictures/phone.jpg" width="260" align="right" alt="The phone page: where you are, what is close by, and today's plan with the next stop">

**On the phone** there is a page for the home screen, served by your own PC: today's plan with the next stop, what is close by, a cost or a note in one line, and your phrasebook. It opens without a signal, and what you write then is sent later. How a phone talks to NineS: [docs/PHONE_API.md](docs/PHONE_API.md).

Set it up once with `.venv\Scripts\python.exe tools\install_nines.py desktop <NineS folder>`, then double-click **NineS**. How it works: [docs/DESKTOP.md](docs/DESKTOP.md). To look around without your own data: `tools\demo_home.py`. The pictures show an invented traveler; map data © OpenStreetMap contributors.

<br clear="right">

---

## Download and set up

1. Click the green **Code** button, then **Download ZIP**, and unzip it (or `git clone` this repo).
2. Copy `.env.example` to `.env` and fill it in: your Discord bot token, your own Discord user ID (`DISCORD_DEFAULT_USER_ID`; NineS will not start without it), the ID of the channel NineS should use (`DISCORD_ALERT_CHANNEL_ID`), an Anthropic (and optionally Gemini and Google Maps) key, a long random `TRACKER_SECRET_TOKEN`, and your own `HOME_LAT` / `HOME_LON`. To copy an ID, turn on Discord's *Settings > Advanced > Developer Mode*, then right-click your name or the channel and choose *Copy User ID* / *Copy Channel ID*.
3. In the Discord Developer Portal, open your bot's **Bot** page and turn off **Public Bot**, so only you can add it to a server. Make NineS's channel private (only you and the bot): NineS posts everything there, including answers to your DMs, location alerts and `/status` with your position.
4. Follow **Running NineS** below. On Windows, double-click `setup_and_test.bat`, then `NineS.bat`.

Your keys and your stored GPS history, journal and chats live on your own computer (`.env` and `data/`), but NineS uses online services to answer: your chats, exact position, address and journal notes go to the AI provider (Anthropic, or Google Gemini); your coordinates go to map, place and weather services (OpenStreetMap servers, Open-Meteo, and Google Maps if you add its key); and NineS's answers are posted on Discord. [SECURITY.md](SECURITY.md) lists exactly what goes where.

**On your own?** #break_room, the meeting room and the shared chat budget below let NineS work next to the author's other agents, which are private and not part of this repo. Leave `AGENTS_CHANNEL_ID` / `AGENT_PEERS` blank (the default) and keep `NINES_MEETING_ROOM=0` (the default in `.env.example`) and NineS runs on its own; the $2.00 daily chat cap then simply applies to NineS alone.

---

## ✨ Key Capabilities for an American Abroad

- **Live Phone GPS -> Discord Bridge (`/tracker` & Webhook):**
  - **Mobile Web Companion (`/tracker`):** Open your personal tracker link in Safari/Chrome on your phone and tap **Start Live Tracking** (keeps screen awake while tracking).
  - **OwnTracks / iOS Shortcuts Webhook (`POST /api/location`):** Hands-free background location updates while your phone is locked in your pocket.
  - **Smart Dwell & Transit Awareness:** Suppresses alerts while you're moving at train/car speeds (`>13.4 mph`) and posts a proactive briefing in your #nines channel (a DM when no channel is set) once you've settled (`15+ minutes`) in a new neighborhood (`>500m`), logging the stop automatically.
- **📸 Multimodal Camera Vision (Menus, Signs, Receipts & Ticket Machines):**
  - Snap and send any photo in #nines, a Discord DM or an `@mention` (the answer is posted in #nines)—NineS translates every item into English, converts every visible price into **USD ($)** using live exchange rates, flags allergens, and gives you **American-English phonetic pronunciation** to order.
- **📓 Integrated Travel Log & Journal (`/log`, `/journal`, `/recap`, `📓` Reaction):**
  - **Passive + Active Logging:** Combines your automatic `15+ minute` GPS dwell stops (`trip_stops`) with personal notes, 1–5 star ratings, and photos (`/log` or reacting with `📓` to any Discord message). Every entry is automatically stamped with your exact GPS coordinates, neighborhood, local time, and °F weather.
  - **AI Narrative & Keepsake Export:** Run `/journal action:story` to weave your notes and stops into a travelogue chapter, or `/journal action:export` to download an **Illustrated HTML & Markdown Travel Journal Book**. Photos in it are links to the pictures on Discord, not copies, and Discord's links expire after a while, so keep your own copy of photos you care about.
- **💬 Real Conversation, Remembered (`/memory`, `/reset`):**
  - Chat is sent to Claude as real multi-turn history (the exchanges since the last memory summary verbatim, usually 8 to 14 of them, older chat as a running summary), stored in SQLite so NineS still remembers after a restart. Follow-ups, corrections and "continue" just work.
  - Runs on **Claude Haiku 5.5** at low effort for everyday replies ($0.10/$0.50 per million tokens, with the system prompt and history served from cache), Sonnet 5.5 for long write-ups.
- **🧠 Autonomous Self-Improvement (`/strategy`, `/rules`):**
  - **GPS Visit Verification:** Tracks whether you actually walked to recommended places (`within 180m`).
  - **One-Tap Emoji Feedback:** React with `👍`/`❤️` or `👎`/`🔇` on any NineS message to train its taste and brevity rules.
  - **Self-Updating Profile:** Automatically refines your `user_strategy_profile` (preferred food/sight categories, walking radius in miles, communication style, and proactive alert thresholds).
  - **Self-Tuning Rules:** A nightly reflection (only on nights after you chatted with NineS; GPS stops alone don't trigger it) reviews the day's chats and reactions and may add up to two standing rules to NineS's own instructions (`data/self_rules.json`), announcing each in #nines. `/rules remove r3` undoes one for good.
- **📬 Proactive Updates & Journal Digests (`/digest`, `/propose`):**
  - More than **5 miles from home (HOME_LAT/HOME_LON)**: a ☀️ morning brief (8–11 AM local) and a 📓 evening journal digest written from the day's GPS stops, notes and photos, saved to the Travel Journal; a 🧳 trip wrap-up when you're back. At home: a weekly digest on Sunday evening if you logged anything.
  - **Code-change proposals:** early on Monday morning (3–6 AM local), only if the past week's log shows errors (or any time with `/propose`), NineS reads its own logs and drafts a Markdown proposal into `proposals/` with evidence, a suggested diff and test steps. It never changes its own code.
- **🏨 Home-Base Hotel Card (`/hotel`), Audio Phrases (`/phrase`), & Offline Pack (`/offline`):**
  - Save your hotel via `/hotel` to get a local-script **"Show to Taxi Driver" Card** and live distance-to-hotel in every briefing.
  - `/phrase` attaches a playable `.mp3` audio pronunciation clip alongside phonetic text.
  - `/offline` generates a downloadable single-page HTML survival guide for subways and dead zones.

---

## 💬 Discord Slash Commands & Interactions

| Command / Action | Description |
| :--- | :--- |
| **Send a Photo (DM / `@NineS`)** | Translate menus, street signs, ticket machines, or receipts + convert prices to **USD ($)** |
| **React `👍` / `👎` / `📓`** | Train NineS's autonomous strategy (`👍`/`👎`) or bookmark any message/photo into your Travel Journal (`📓`) |
| `/tracker` | Get your private mobile GPS tracker URL + OwnTracks / iOS Shortcuts webhook setup |
| `/checkin <location>` | Manually set your location (address, landmark, or `lat, lon`) and get an instant briefing |
| `/briefing` | The full Neighborhood Report for where you are now, including things going on (also: say "brief me") |
| `/nearby <category>` | Find verified nearby coffee, restaurants, pharmacies, ATMs, metro stations, or sights |
| `/hotel <name_or_address>` | Save your hotel/Airbnb home base & generate a local-script **"Show to Taxi Driver"** card |
| `/log <note> [rating] [photo]` | Save a personal memory, food review (1–5 ⭐), or photo stamped with live GPS & °F weather |
| `/journal <view\|story\|export>` | View your chronological log, generate a polished AI travelogue, or export an HTML/Markdown book |
| `/recap [hours]` | Build an evening trip-journal recap from your confirmed `15+ min` stops and miles walked |
| `/phrase <situation>` | Get survival phrases in local script + **American phonetic pronunciation** + playable `.mp3` audio |
| `/convert <amount> [currency]` | Convert local prices to USD ($) + view local tipping & card payment norms |
| `/prep <destination>` | Pre-trip checklist for US citizens (visas/ETIAS, plugs/voltage, medications, USD rates, advisories) |
| `/offline` | Download a self-contained HTML Offline Pocket Survival Pack for your current city |
| `/emergency` | Get local 911 equivalents, closest hospitals/pharmacies, and US Embassy contact details |
| `/strategy <view\|evolve\|reset>` | View what NineS has learned about your travel style, trigger a reflection pass, or reset |
| `/rules <view\|remove\|reset>` | The rules NineS added to its own instructions; remove one by id (never relearned) |
| `/memory` | What NineS remembers of your conversation (recent turns + summary) |
| `/digest [days]` | Write a journal digest of the last N days right now |
| `/propose [focus]` | Draft a code-change proposal from NineS's own logs into `proposals/` |
| `/status` | View your last synced GPS coordinates, stationary dwell time, weather in °F, and USD rate |
| `/proactive <True/False>` | Toggle the automatic briefing (posted in #nines) when your phone settles in a new neighborhood |
| `/reset` | Clear NineS's short-term memory of your recent conversation |
| `/trip <add\|list\|show\|ready\|plan\|note\|edit\|use\|remove\|restore>` | Your trips: save upcoming trips, count down to them, plan them day by day, keep notes, tick off what is left to do |
| `/itinerary <plan\|show\|clear\|save\|saved>` | The day-by-day itinerary of the trip in focus |
| `/settings <view\|set\|reset>` | View or change NineS's settings while it runs (no restart) |
| `/keyword <add\|remove\|list\|test\|reset>` | Teach NineS your own words for kinds of places |
| `/meeting [show]` | The agents' meeting room: who is there, their plans, NineS's notes (read-only) |
| `/restart` | Restart NineS to load new code (background service only) |
| `/help` | Everything NineS can do, and every command |

---

## 🚀 Running NineS

On macOS or Linux you need Python 3.11 or newer (`python3 --version`; a Mac's built-in Python is often older, so install one from python.org or Homebrew if needed). The first time, create the Python environment:

```bash
cd "/path/to/NineS"
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Then, every time:

```bash
cd "/path/to/NineS"
source .venv/bin/activate
python run.py
```

On Windows, double-click `NineS.bat` (it sets everything up the first time), or from a command window in the NineS folder:

```powershell
.venv\Scripts\python.exe run.py            # the full bot (Discord + phone tracker server)
.venv\Scripts\python.exe -m nines.run      # the 1.2.0 entry point with crash-safe exit codes (see below)
```

## Run NineS in the background (recommended)
```bash
./install_service.sh     # start now + at every login, auto-restart on crash, keeps the Mac awake
tail -f logs/nines.log      # watch the live log
./uninstall_service.sh   # stop and go back to running ./NineS.bat in Terminal
```
`https://<your-tunnel>/health` answers only `{"ok": true}` to anyone. Add your phone-tracker token to see the full status: whether Discord and Claude are connected, the model names, usage, the last error, when the last GPS point arrived, and the latest daily database backup (in `data/backups/`, last 14 days kept). See *NineS 1.2.0* below.

## Moving NineS to Windows
1. **On the Mac:** `./export_for_windows.sh` makes `NineS-transfer-<date>.zip` next to the NineS folder
   (code, `.env` with your keys, and `data/` with your journal, settings and keywords). Move it privately.
2. **On Windows:** install Python 3.11+ from python.org (tick *Add python.exe to PATH*), unzip, then
   double-click **`NineS.bat`** once. It creates `.venv`, installs everything and starts NineS in a window.
   Check it comes online in #nines, then close it.
3. Double-click **`install_service_windows.bat`** to run NineS in the background: it starts at sign-in, restarts
   after crashes and `/restart`, and keeps the PC awake. Remove with `uninstall_service_windows.bat`.
4. **Tailscale:** install Tailscale on the PC, run `tailscale funnel --bg 8765`, put the new `https://…ts.net`
   address in `.env` as `PUBLIC_TRACKER_URL`, restart NineS, then paste the new OwnTracks link from `/tracker`.
5. **Stop NineS on the Mac** (`./uninstall_service.sh`): only one computer should run NineS at a time.

---

## 📈 NineS 1.1.0: Reply-Time Metrics

After every Discord reply, NineS appends one line to `logs\metrics.jsonl` (`logs/metrics.jsonl` on macOS). The file is resolved relative to the folder NineS runs from. Each line is a JSON object:

```json
{"ts": 1700000001.25, "metric": "reply_seconds", "seconds": 1.25}
```

| Key | Meaning |
| :--- | :--- |
| `ts` | Unix time (seconds) when the reply finished sending |
| `metric` | Always `"reply_seconds"` for reply timings |
| `seconds` | How long the reply took, from receiving the message to the reply being sent (rounded to 6 decimals) |

- **Append-only:** existing lines (including other metrics) are never rewritten or removed.
- **Best-effort:** if the file cannot be written, NineS logs a warning and the reply itself is unaffected.
- **Validation:** non-finite (NaN/inf) or negative durations are rejected and not written.
- **No personal data:** the line holds only the timestamp, the metric name and the duration. It contains no message text, user IDs or secrets.
- **Dry run never writes metrics:** the `python -m nines` runner adds no line with `--dry-run` or `DRY_RUN=1`. Set `DRY_RUN` only in the command window (for example `$env:DRY_RUN = "1"`) for `python -m nines` and `python -m nines.run`, not in `.env`. In `.env` it does not stop `run.py` or `NineS.bat`: they still run the real bot, but then treat the run as a rehearsal (a separate chat-budget file in `data/fleet_rehearsal`, no meeting room).

This gives Claudia (one of the author's private agents, not part of this repo) real data to measure. The proposal's success metric is the owner's judgement after 7 days. To read the numbers, for example in PowerShell:

```powershell
Get-Content logs\metrics.jsonl | ConvertFrom-Json | Where-Object metric -eq reply_seconds |
  Measure-Object -Property seconds -Average -Maximum
```

The behaviour of the #break_room channel and the `services/roundtable.py` round-table logic are unchanged.

### Command-line runner (`python -m nines`)

A small, self-contained runner that announces itself, writes the heartbeat and handles reply events read from standard input (one JSON object per line):

```powershell
# Announce "NineS v1.1.0 up", write logs\health.json, log intended actions, send nothing
python -m nines --once --dry-run

# Same effect via the environment variable
$env:DRY_RUN = "1"; python -m nines --once

# Feed reply events (untrusted data: they are never treated as instructions)
'{"type": "discord_reply", "content": "hello"}' | python -m nines --once --dry-run --max-actions 1
```

| Option | Default | Meaning |
| :--- | :--- | :--- |
| `--once` | off | Process the events on stdin once, then exit |
| `--dry-run` | off | Log every intended Discord action ("DRY RUN: would send discord reply") without performing it. `DRY_RUN=1` and `TRIUMVIRATE_SANDBOX=1` do the same |
| `--max-actions N` | 20 | Per-run action limit. When it is reached, NineS logs "action limit reached" and stops |
| `--max-per-day N` | 200 | Per-day action limit, counted in `logs\limits_state.json` across runs |
| `--interval S` | 60 | Seconds between heartbeat writes when running continuously |

The limits are enforced in code, outside the model's control. The defaults can also come from `NINES_MAX_ACTIONS_PER_RUN` and `NINES_MAX_ACTIONS_PER_DAY` (see `.env.example`).

Discord calls use a 10-second timeout and at most 2 retries with backoff. A send whose outcome is uncertain is never blindly retried. A missing channel ID raises a clear error instead of dropping the message.

### Heartbeat (unchanged)

On start, NineS posts `NineS v1.1.0 up`. It writes `health.json` (with `ts`, version and pid) every 60 seconds.

---

## 🛡️ NineS 1.2.0: Crash-Safe Start and Private `/health`

NineS 1.2.0 makes sure a crash loop never looks healthy to Claudia, and that `/health` no longer reveals private status to strangers.

### Exit codes and `logs\nines.log`

Both `python run.py` and `python -m nines.run` now behave as follows:

- **Any error ends with a non-zero exit code.** The old `os._exit(0)` is gone. NineS shuts down cleanly, then exits with code `1`, so the Windows service loop (and Claudia) can see the failure.
- **The full traceback goes to `logs\nines.log`** (`logs/nines.log` on macOS). Every line carries a timestamp. Tokens and other secrets are never written to the log.
- **The heartbeat starts only after Discord has connected** (`on_ready`). If NineS cannot log in to Discord, `health.json` is never written and no `NineS vX.Y.Z up` message is posted, so a failing start is never reported as healthy.

| Exit code | Meaning |
| :--- | :--- |
| `0` | Clean shutdown, or a dry run that finished |
| `1` | NineS stopped because of an error. The traceback is in `logs\nines.log` |
| `2` | Invalid command-line arguments (argparse) |

```powershell
# Normal start (needs DISCORD_BOT_TOKEN or DISCORD_TOKEN in .env)
python -m nines.run

# Check what it would do, without connecting to Discord or opening any network connection
python -m nines.run --dry-run

# After a failure: see the exit code and the newest log lines
python -m nines.run; $LASTEXITCODE
Get-Content logs\nines.log -Tail 40
```

In dry run (`--dry-run`, `DRY_RUN=1` or `TRIUMVIRATE_SANDBOX=1`), NineS logs `dry run: would connect to discord` and stops. It sends nothing, opens no connection and does not write `health.json`.

### Token-gated `/health` on the tracker server

| Request | Response |
| :--- | :--- |
| `GET /health` without a token, or with a wrong token | Exactly `{"ok": true}` |
| `GET /health` with the phone-tracker token | `ok`, plus model names, usage, the last error and the other status fields |

Use the **same token the phone tracker uses** (`TRACKER_SECRET_TOKEN` in `.env`). Send it in one of these ways:

```powershell
# Preferred: a header, so the token does not end up in proxy or browser history
curl.exe -H "Authorization: Bearer <your tracker token>" https://<your-tunnel>/health
curl.exe -H "X-Tracker-Token: <your tracker token>" https://<your-tunnel>/health

# Also accepted
curl.exe "https://<your-tunnel>/health?token=<your tracker token>"
```

- The token is compared in constant time (`hmac.compare_digest`).
- If no token is configured, the private status is never shown. Every caller gets `{"ok": true}`.
- Query text is treated as untrusted data. Anything other than the exact token gets the public answer.
- The server that `run.py` starts checks `TRACKER_SECRET_TOKEN` only; you don't need to set anything else. The separate small stdlib tracker app in `nines/tracker.py` (not started by `run.py`; it is used by the tests) reads `TRACKER_TOKEN` or `PHONE_TRACKER_TOKEN` instead.

### Measuring the change

The proposal's success metric is the **owner's judgement after 7 days**. The evidence for that judgement is in the logs:

- `logs\nines.log`: timestamped start, `on_ready` and error lines, with full tracebacks for every failed start.
- `health.json`: only written while Discord is actually connected.
- `logs\metrics.jsonl`: reply timings, unchanged from 1.1.0.

```powershell
# Failed starts in the last week
Select-String -Path logs\nines.log -Pattern "Traceback" | Measure-Object
```

### Unchanged

The `#break_room` behaviour, `services/roundtable.py`, risk caps, budgets, credentials and `.env` handling are not changed. The `python -m nines` runner still announces `NineS v1.1.0 up`.

---

## 💸 NineS 1.3.0: Fewer Tokens, Stricter #break_room Call-Outs

Details and decisions: `docs/CHANGES_1.3.0.md`. `python -m nines.run` and the heartbeat now report version 1.3.0 (the `python -m nines` runner still announces `NineS v1.1.0 up`).

### Token economy
- **Nightly reflection only after you chatted.** The Sonnet reflection runs when there is at least one new question since the last reflection (and either a reaction/rating/visit signal or 6 new questions). GPS stops on their own never trigger it. The marker lives in the database (`reflection_state` table, created automatically), so restarts don't reset it. `/strategy evolve` still runs a reflection whenever you ask.
- **Stable chat history.** The verbatim history starts right after the last memory summary and only grows until the next summary, so the beginning of each request is identical to the previous one and is served from the prompt cache. It can never exceed 40 turns.
- **Only today's plan in chat.** While you are on a saved trip, ordinary questions carry just today's itinerary section (by the local date where your phone is), without the long map links. Ask about "tomorrow", a weekday or a date and that day's section is added. On a day with no section NineS gets a one-line pointer to the next planned day. Asking about the trip, `/itinerary show` and revisions still use the whole itinerary, and an itinerary whose days NineS can't tell apart is sent as before.
- **No reflection from GPS alone, by any route.** The background reflection that runs once 4 signals have piled up also waits for a new question from you.

### #break_room (`services/roundtable.py`)
- **Zapp and NineS** answer when their name appears anywhere in the message, in any case (`so nines what's nearby`), except as a possessive (`Zapp's P&L`).
- **Key** is an ordinary word, so Key answers only to a **call-out**: a Discord @mention, `@Key`, the name first in the message (`Key what's for dinner`, also after hey/hi/hello/yo/thanks/good morning), the capitalised name with a comma or colon (`ok Key, go on`), or a closing `, Key?`. "The key to this is..." calls nobody; such a message is open to all three, who may each stay quiet.
- A message that names Claudia is left alone by all three.
- **All three at once:** `everyone`, `everybody`, `all of you`, `all three`, `you all`, `y'all`, `you guys` anywhere, or `@team` / `@all` / `@agents` / `@everyone`. The word `team` counts only as a call-out (`Team, ...`, a leading `team`, a closing `, team`), not inside a sentence.
- **Commands:** only known command words are commands (`!help`, `!status`, `!health`, `!restart`, `!pause`, `!resume`, `!plan`, `!refresh`, `!pending`, `!approve`, `!reject`, `!undo`, `!raise`, `!judgement`, `!inventory`, `!list`, `!spend`, `!history`, `!forget`, `!add`, `!price`, `!stop`, `!positions`, `!report`, `!proposal`, `!apply`, `!revert`, `!commands`), still only with the agent named. Any other `!word` is ordinary text.
- Each answer is shown the last 20 lines (at most 3,500 characters) of the channel, the once-a-day start prompt the last 10; the log file is trimmed on every 50th message instead of every message.
- `services/roundtable.py` changed, so copy it to Key and Zapp and check the three hashes match before restarting (see `CLAUDE.md`).

### 1.5.0: NineS in the meeting room (`services/meeting.py`, `services/partners.py`)
NineS takes its seat in the agents' meeting room (#meeting_room) with Zapp, Meowth, Morpheus, Key and Claudia: the agents talk, give advice, make plans, keep short notes and write ideas up for Owner. The room's rules are `services/partners.py`, the same file byte for byte in every agent (REVISION 2, sha256 `c01d8e05...a5`, pinned by `tests/unit/test_v150_meeting_room.py`). NineS's desk holds only facts about NineS (version, rules learned, code ideas written, today's chat budget), never where Owner is or anything from his trips, journal or chats. It has no settings the room can change. Every model call is checked against and counted in the fleet chat budget as bot-to-bot talk. `/meeting` (status, plans, memory) is read-only. `NINES_MEETING_ROOM=0` in `.env` keeps NineS out; the room's own switch is Zapp's `!partner` or its window.

### 1.5.1: NineS hears Smith
Revision 3 of the shared `services/roundtable.py` and `services/partners.py`: Smith, the security agent, is at the table in #break_room and #meeting_room. See `docs\CHANGES_1.5.1.md`.

### 1.6.0: many trips, and places that are not where you are (`services/trip.py`, `services/places.py`)
NineS keeps as many trips as you like instead of one. Say "I'm going to Tokyo March 3-10" or use `/trip add`: the trip is saved (dates optional), counted down to (a heads-up 14, 7 and 1 days before; `/settings set trip_reminders off`) and planned day by day only when you ask ("plan my Tokyo trip", `/trip plan`). `/trip list`, `show`, `note`, `edit`, `use`, `remove` and `restore` manage them; `/itinerary` still works for the trip in focus. The file is `data\trips.json` (store version 2; the pre-1.6.0 file is kept as `data\trips.v1.bak.json`).

NineS also answers about places the phone is not in: "any good spots in Wedding?", "best ramen in Shinjuku", "brief me on Lisbon", "what did I do in Munich?". A local check (no model call) spots a named place, one short model call confirms it, the map says where and how big it is (`PlaceResolver`, cached for a day), and the answer is built from searches, weather and money facts THERE. `/nearby`, `/briefing`, `/log` and `/digest` take a `place:`; `/log` takes a `when:`. `/settings set place_lookup off` switches it off. In #break_room NineS adds only public map facts about a place Owner asks it about. See `docs\CHANGES_1.6.0.md`.

### 1.4.0: the fleet's shared daily chat budget
- All of Owner's agents now share ONE chat budget: $2.00 a day for the whole fleet, of which bot-to-bot talk in
  #break_room may use at most 75% ($1.50). The rules are in `services/fleet_budget.py` (the same file, byte for
  byte, in every agent); NineS's glue is `services/fleet_gate.py`. The day's numbers are in
  `chat_budget.json` in the fleet folder: `C:\AI Agent\fleet` on Windows, `data/fleet` inside the NineS folder on
  macOS/Linux, or the folder you set as `FLEET_BUDGET_DIR` in `.env`.
- Counted: ordinary chat with NineS in #nines, its answers in #break_room, and its once-a-day message to another
  agent. NOT counted and never blocked: morning briefs, arrival briefings, journals, reflections, proposals and
  every slash command.
- When the day's budget is used up NineS says so in #nines and gives its no-model answer; in #break_room it stays
  quiet. If the budget file cannot be read, NineS does not chat (fail closed).
- To lower the cap: `chat_budget_settings.json` in that folder with `{"daily_cap_usd": 1.0}` (0 = no chat).
  The file can only lower the cap, never raise it above $2.
- `services/roundtable.py` is unchanged (revision 2). Details: `docs/CHANGES_1.4.0.md`.

### 1.3.1: Meowth joins #break_room (`services/roundtable.py` revision 2)
- **Meowth**, Owner's stock-fund trading agent, is the fourth member. NineS knows its name and its role, answers it when it writes to NineS (the same daily limits as for Zapp and Key), and may pick it for its own daily message.
- `Meowth` matches as a whole word anywhere, like Zapp and NineS (not as a possessive, `Meowth's`).
- `!orders` is a new command word (Meowth's): "@NineS !orders" now shows NineS's help like other command words.
- "all three" and "all four" call everyone only as a call-out, like "team": first in the message (also after hey/hi/
  thanks/good morning) before a comma or colon ("All four, ...", "hey all three: ..."), with the capital before a
  comma or colon ("ok All three, go"), or at the end after a comma ("what now, all four?"). So "Meowth, why are all
  three funds down?" and "Meowth, of all three, which is best?" are for Meowth alone. "all three of you" and "all
  four of you" call everyone anywhere. Not a call-out: "good morning all four" (no comma). A closing list such as
  "are you holding SPY, QQQ, all three?" still calls everyone.
- Settings: add `Meowth=<its bot user id>` to `AGENT_PEERS` in `.env`. Without it NineS treats Meowth's messages like any other bot's and ignores them.
- The file must be identical in every agent: Key, Zapp and Meowth get the same revision in their own updates.


## 🧭 NineS 2.x: one line of code, and it looks after itself

- **One installer for every version** (`tools/install_nines.py upgrade <home>`): checks the release, zips a backup, switches, waits for the heartbeat, and goes back by itself if the new version stays silent. `ready` and `status` also say in plain words what is missing from `.env`.
- **`/health`** in Discord and a **status page** in the browser (the *Status page* button under `/tracker`): green, amber or red, a line per check, and the last 7 days in numbers. Neither ever shows a position.
- **NineS keeps its own numbers** (`data/metrics.json`: counts only). `tools/iteration_brief.py <home>` prints them with the log's warnings grouped by cause, so the next version starts from what really happened.
- **`/whatsnew`** shows any version's changes; after an update across several versions NineS lists what you missed.
- **`/help`** opens one short "start here" card with page buttons; `/help find:trip` finds a command.
- **Quieter and lighter**: no weather or exchange-rate lookups for background location points, a pause after a failed weather lookup, a heads-up when the phone goes quiet, and a log where a dropped connection is one line.
- `windows\ops_status.ps1` says the verdict first and what to do. Every version is described in `docs/CHANGES_<version>.md`, and `ITERATION_LOG.md` keeps the running record.

## 🗂️ What's in this repo

A short description of every file and folder, so you know what each one is for before you open it.

### Start here

| File | What it does |
| --- | --- |
| `README.md` | This page: what NineS does, how to set it up and how to run it. |
| `USER_GUIDE.txt` | The plain-text user guide, step by step (written for 1.1.0; later features are described in this README and in `docs/CHANGES_<version>.md`). |
| `.env.example` | Template for your private settings. Copy it to `.env` and fill in your own keys; `.env` is never uploaded. |
| `requirements.txt` | The Python packages NineS needs (installed automatically by `setup_and_test.bat` / `NineS.bat`). |
| `CHANGELOG.md` · `VERSION` | What changed in each version, and the current version number. |
| `SECURITY.md` | How keys and personal data are kept safe, and how to report a security problem. |
| `LICENSE` | The MIT licence: anyone may use, change and share NineS. |
| `CLAUDE.md` | The author's own operating notes for Claude Code on the author's PC (where things live, rules for changing code). The other agents it names are private and not in this repo. |

### Programs you run

| File | What it does |
| --- | --- |
| `run.py` | Starts the full bot: the Discord bot plus the phone-tracker web server. |
| `bot.py` | The Discord bot itself: slash commands, chat replies, the #break_room and meeting-room glue. |
| `config.py` | Reads `.env` and checks that every required setting is filled in before NineS starts. |
| `heartbeat.py` | Writes a small "I'm alive" file that other tools (and other agents) can check. |
| `debug_session.py` | The full self-test: runs NineS's checks in phases (settings, database, stop detection, #break_room and more) without contacting anyone. |

### Windows launchers (double-click)

| File | What it does |
| --- | --- |
| `setup_and_test.bat` | First-time setup: creates the Python environment, installs packages and runs the tests with your keys removed. |
| `NineS.bat` | Runs NineS in a window (sets itself up on first use). |
| `install_service_windows.bat` | Runs NineS in the background: starts at sign-in, restarts after a crash or `/restart`. |
| `uninstall_service_windows.bat` | Stops the background task and removes it. |
| `setup_ops_line_windows.bat` | Sets up the optional "ops line": a second Discord bot that lets you ask Claude on your PC to check, fix and restart NineS from your phone. |
| `NineS-ops.bat` | A backup way to open that ops line as a Claude Code terminal session. |
| `_claude_heartbeat_check.bat` | Compiles the main files and runs `debug_session.py`; if both pass, it **restarts the background NineS** (about 15 s offline) and shows `health.json`. Results go to `logs\claude_heartbeat_check.txt`. |
| `rename_to_NineS.bat` | One-time helper that moved an older "9S" install to the "NineS" name. |

Every `.bat` file starts with a safety guard: inside a version folder named `NineS_v…` it does nothing, so an unpacked copy can never start a second NineS by accident.

### Mac launchers

| File | What it does |
| --- | --- |
| `install_service.sh` | Runs NineS in the background on a Mac (starts at login, restarts after a crash). |
| `uninstall_service.sh` | Stops that background service. |
| `export_for_windows.sh` | Packs NineS (code, your `.env` and `data/`) into one zip to move it to another computer. Keep that zip private. |

### Folders

| Folder | What's inside |
| --- | --- |
| `services/` | The brains of NineS, one file per job (listed below). |
| `nines/` | The command-line agent (`python -m nines`) and the crash-safe entry point (`python -m nines.run`): action limits, reply-time metrics, health file and the private `/health` check. |
| `web/` | The phone-tracker web server (`server.py`) and the page your phone opens to share its location (`templates/tracker.html`). |
| `windows/` | PowerShell scripts behind the Windows launchers: install, uninstall, restart, the keep-running loop, the ops line setup and a read-only status report (`ops_status.ps1`). |
| `tools/` | Release helpers. `install_nines.py` installs any release next to the running one and rolls it back (it needs the home-folder layout with a `CURRENT` file, see `docs/CHANGES_2.0.0.md`; a plain download does not need it). `make_release.py` writes the checksum manifest and builds a version folder or a release zip. `smith_peer.py` adds or removes the author's Smith agent from the #break_room list. |
| `tests/` | Automated tests: `unit/` checks each part on its own, `acceptance/` checks whole features. |
| `evals/heldout/` | Extra tests kept separate while the code was written, used to check the finished build fairly. |
| `docs/` | The build and review record: design, contract, evaluation plan, independent reviews, verification reports, cost report, a manifest of file checksums for the release, and the change notes for each version (`CHANGES_<version>.md`). |
| `.github/workflows/` | Runs the tests and a secret scan on GitHub for every push and pull request. The scan cannot stop an upload: it flags any key or password it finds in what was pushed, so you can remove it and change that key at once. |

### `services/`, file by file

| File | What it does |
| --- | --- |
| `agent.py` | Decides how NineS answers: builds the prompt, picks the model, and decides which self-learned rules it may adopt. |
| `llm.py` | One connection to the AI models (Claude, or Gemini as a backup), with prompt caching to keep costs down. |
| `memory.py` | Remembers your conversations across restarts and keeps a running summary. |
| `location.py` | Finds places near you (food, sights, services), with filters such as price and "open now". |
| `categories.py` | The list of every kind of place NineS can look up. |
| `places.py` | "Elsewhere mode": answers about a place you name rather than where your phone is. |
| `trip.py` | Your trips: dates, notes and day-by-day plans for places you're going. |
| `journal.py` | Builds the Travel Log & Journal and its exports. |
| `bookings.py` | Flights, stays and tables of a trip, read from a pasted confirmation or typed in. |
| `finds.py` | The last answers to place searches, shown at once and without internet. |
| `mentions.py` | The places an answer names, for the numbered pins beside the conversation. |
| `recall.py` | One search over kept places, journal, stops, trips, bookings, costs, phrases and past answers. |
| `spending.py` | What a trip costs: one typed line becomes an amount, a currency and a kind; budget and table. |
| `today.py` | The day you are on during a trip, and the trip as a calendar file. |
| `keeps.py`, `phrases.py` | The places you kept and your phrasebook (`data/`, on your computer only). |
| `storage.py` | The local database (stops, GPS history, journal). |
| `backup.py` | Makes a daily copy of the database and keeps the last 14. |
| `updates.py` | Things NineS posts without being asked: away-from-home alerts, trip countdowns, morning briefs, journal digests, nightly reflection. |
| `live_config.py` | Settings and keywords you can change from Discord while NineS runs. |
| `proposals.py` | Reads NineS's own logs and drafts suggested code fixes for you to review. NineS never changes its own code. |
| `weather_currency.py` | Weather, currency and handy country facts for an American traveler. |
| `tts.py` | Makes short audio clips that pronounce a word or phrase in the local language. |
| `roundtable.py` | Rules for the shared #break_room channel with your other agents (identical copy in each agent). |
| `partners.py` · `meeting.py` | The shared "meeting room" where agents work things out together (`partners.py` is identical in each agent; `meeting.py` is NineS's seat). |
| `fleet_budget.py` · `fleet_gate.py` | One shared daily spending cap on AI chat across all agents (`fleet_budget.py` is identical in each agent; `fleet_gate.py` is NineS's side). |

## License

[MIT](LICENSE).
