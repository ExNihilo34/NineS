# NineS 1.3.0 - changes

Built from `nines_v1.2.0` (left untouched). Two requirements: A, token economy; B, the shared
`#break_room` rules in `services/roundtable.py`.

## What changed, per file

| File | Change |
| --- | --- |
| `nines/__init__.py` | `RUNTIME_VERSION = "1.3.0"` (docstring too). `__version__` stays `"1.1.0"` because locked tests pin it. |
| `heartbeat.py` | Docstring example only: `"1.2.0"` -> `"1.3.0"`. No code change. |
| `services/storage.py` | New table `reflection_state` and four methods: `latest_conversation_turn_id`, `get_reflection_state`, `save_reflection_state`, `count_chat_turns_since_reflection`. |
| `services/updates.py` | `nightly_review` now asks the new `review_due(uid)`, which reads the database instead of an in-memory counter. |
| `services/agent.py` | `evolve_strategy` stores the reflection marker when it completes; `_maybe_schedule_auto_evolve` also needs a new chat turn; new `local_today()`; the on-trip chat context passes the local date and the message and gets today's section (plus a day the message asks about); explicit trip questions ask for `full=True`. |
| `services/memory.py` | `messages()` anchors the history window after the last summary; new `history_drop()`, `HISTORY_HARD_CAP = 40`, `HISTORY_DROP_STEP = 8`. |
| `services/trip.py` | New `itinerary_days()`, `today_section()`, `compact_section()`, `mentioned_days()`; `trip_context(trip, today=None, full=False, prompt="")`. |
| `services/roundtable.py` | Call-out addressing, known command words, trim every 50th append, smaller transcript. Details below. |
| `bot.py` | One comment (the `!command` branch). No behaviour change. |
| `README.md`, `USER_GUIDE.txt`, `CLAUDE.md` | Short 1.3.0 sections. |
| `tests/unit/test_v130_reflection_context.py` | New, 58 tests (requirement A). |
| `tests/unit/test_v130_roundtable.py` | New, 66 tests (requirement B). |

No existing test was edited or deleted. No new dependency. `.env` handling untouched.

## Requirement A - token economy

### Nightly Sonnet reflection only after new chat turns

Before: `nightly_review` ran `evolve_strategy` (Sonnet, long form) when
`signal_count_since_reflection > 0` or 6 answered questions had been counted in memory. A new GPS
stop, or a GPS match with a recommended place, raises that signal count, so a day of walking with no
chat triggered a reflection. The question counter lived in memory and was lost on every restart.

Now (`UpdateScheduler.review_due`):

1. Count the traveler's questions (`role = 'user'` rows in `conversation_turns`) with an id above
   `reflection_state.last_reflected_turn_id`. Zero -> no model call, whatever the signals say.
2. Otherwise reflect when there is any signal, or at least `REVIEW_MIN_TURNS` (6) new questions. This
   second condition is the 1.2.0 one; it is kept so the change can only reduce calls, never add any.

`evolve_strategy` writes the marker (time and the newest turn id it could see, read before the model
call) whenever a reflection completes, including `/strategy evolve` and the offline heuristic path.
A failed reflection does not move the marker, so it is tried again the next night, as before.

The same rule now also guards the background trigger in `services/agent.py`
(`_maybe_schedule_auto_evolve`, 4 or more signals). It runs after every `ask()`, including
`ask(remember=False)` (morning brief, arrival briefing), and after a reaction; in 1.2.0 four GPS stops
plus a morning brief caused a Sonnet reflection with no chat at all. It now returns unless
`count_chat_turns_since_reflection(user_id) > 0`. The third trigger, the keyword-driven
`_schedule_evolve`, only fires from a remembered chat question, so a new turn always exists there;
it is unchanged. `/strategy evolve` is a request by the owner and is not gated.

### Storage migration

`CREATE TABLE IF NOT EXISTS reflection_state (user_id INTEGER PRIMARY KEY, last_reflected_at REAL,
last_reflected_turn_id INTEGER)` inside `init_db()`. Additive; no existing table or row is altered;
running it twice is harmless; a 1.2.0 database gains an empty table on first start. Until the first
1.3.0 reflection writes a row, `count_chat_turns_since_reflection` falls back to the turns newer than
`user_strategy_profile.last_reflection_at` (all turns if there never was a reflection). Going back to
1.2.0 code is safe: it ignores the extra table. Conversation turn ids are `AUTOINCREMENT`, so `/reset`
or pruning can never make an old id reappear.

### History window anchored after the last summary

Before: `messages()` sent the newest 16 turns after the summary. Between two summaries 16 to 28 turns
exist, so the window slid forward by one exchange with every question and the cached prefix was
invalidated each time.

Now: with a summary, every turn after `through_turn_id` is sent. The window starts at 16 turns right
after a summary and grows to 28, where `summarize()` (unchanged) folds the oldest 12 and the anchor
moves once. Between summaries each request is the previous one plus one exchange.

- Hard cap: if summaries stop being written, at most 40 turns are sent; past that the oldest are left
  out 8 at a time, so even then the start of the window moves once every 4 exchanges.
- No summary yet (`through_turn_id == 0`): the newest 16 turns, exactly as in 1.2.0, as instructed.
  That means the first 28 turns of a fresh conversation (or after `/reset`) still slide; see limits.
- The summary text itself was already sent in the newest user turn, after the history, so it does not
  disturb the prefix. Not changed.

### Only today's itinerary section in the chat context

`trip_context()` used to append `itinerary[:5000]` to every ordinary chat prompt while the phone was
at the trip's destination. Now it appends `today_section()`:

- **Today's section**: the part under the day heading that matches today's date.
- **Another day the message asks about** is added as well (at most 2): "tomorrow", "the day after
  tomorrow", "yesterday", a weekday name, or a date ("Nov 17", "17 November", "11/17", "the 17th").
  So "where's dinner tomorrow night" gets today's and tomorrow's sections. If that day has no section,
  one line says so.
- **Size of each section** (`compact_section`): link targets are removed, keeping the visible text
  (`[Tresor](<https://...>)` -> `Tresor`; the directions icon goes with its link). A day with Google
  Maps links is mostly URL, and the first build's 1,800-character cap cut such a day before the
  evening. The cap is now 4,000 characters after stripping, and a longer section is cut after the last
  whole line that fits, with a one-line note. The saved itinerary itself keeps its links.
- **Today has no section**: one line with the next planned day and its first line, or a plain "no
  section for today" line.
- **No day sections recognised at all**: the first 5,000 characters of the itinerary, exactly the 1.2.0
  block, with one log line per saved itinerary. The plan is never dropped because of its formatting.

Day headings recognised: `**Fri Nov 13**`, `## Friday, November 13th`, `Saturday, 14 November`,
`Sat 11/14`, `**Nov 15**`, a leading emoji or `- ` / `* `, `Day 2: Museums` and `Day 2` without markup,
`**Day 2 · Sat Nov 14 · Mitte**`. A heading has nothing after its date, or a separator and a title of at
most 48 characters; "Monday Nov 16 the museums are closed." and "Sat Nov 14 is the big night" stay
body text. A section ends at the next day heading or at "Before you go".

"Today" is the date in the weather service's timezone for the phone's position (`local_today`), which
is the trip's local date because this path only runs when the phone is within the trip radius. If
the timezone is unknown the PC's date is used.

The whole itinerary is still used where it is asked for: a message the trip router classifies as
`trip_question` (`trip_context(..., full=True)`), `/itinerary show`, saved threads, and revisions
(`_itinerary_prompt`), none of which changed. `TripPlanner.should_check` is unchanged: the "tomorrow"
questions do not trip it, so they cost no routing call and take the path above.

## Requirement B - `services/roundtable.py`

Still one standard-library-only module with no NineS imports. Every public name and signature is
unchanged (a test checks them and loads the file under another module name). New module-level names:
`called_out()`, `name_addressed()`, `PLAIN_WORD_NAMES`, `EVERYONE_CALLOUTS`, `EVERYONE_TAGS`, `OTHER_NAMES`, `COMMAND_WORDS`,
`START_MEMORY_LINES`, `TRIM_EVERY`. `EVERYONE_WORDS` no longer contains `"team"`.

### Who is addressed (`names_in`)

`PLAIN_WORD_NAMES = frozenset({"key"})` lists the agent names that are also ordinary English words.

**Names not in that set (Zapp, NineS, and Claudia)** address as in 1.2.0: the whole word anywhere in
the message, in any case ("what do you think NineS?", "so nines what's nearby"). New: a possessive
does not address ("Zapp's P&L is up" talks about Zapp).

**Names in that set (Key)** address only as a call-out (`called_out`):

| Form | Example | Case |
| --- | --- | --- |
| Discord mention or `@Name` | `<@id>`, `@Key`, `@key` | any |
| Leading the message, optionally after hey / hi / hello / yo / gm / thanks / thank you / good morning / good evening; not as a possessive (`Key's list...`) | `Key what's for dinner`, `hey key ...` | any |
| Name with comma or colon anywhere | `ok Key, go on`, `Zapp and Key: thoughts?` | first letter capital |
| Closing vocative | `what do you think, Key?` | any |

The capital is required mid-sentence so that "I lost my key, again" addresses nobody. A message that
names nobody is, as before, open to all three with PASS allowed.

Decisions:

- "Key, ask Zapp about BTC" addresses both, as in 1.2.0.
- **"team":** addresses all three only as a call-out (`@team`, `Team, ...`, a leading `team`, a closing
  `, team`). `@all` and `@agents` also address all (only with the @; "all good here" does not).
- **Other everyone words unchanged:** `everyone`, `everybody`, `all of you`, `all three`, `you all`,
  `y'all`, `you guys` still address all three anywhere in a message. The request named only "team", and
  Key's existing roundtable test expects "what do you all think?" to address everyone. (`@everyone`
  works through this rule.)
- **Claudia:** not at the roundtable. A message that names her ("Claudia, restart Key", "can claudia
  restart things?") counts as named for somebody else and is ignored by all three, instead of being
  open to all. `names_in` returns `"Claudia"` in that case, the one place its result can hold a name
  that is not a peer. In 1.2.0 such a message was open to all three.
- **Agent to agent:** a peer's message triggers a reply only when it names this agent by the same rules
  (`outgoing()` always uses the @mention, so real exchanges are unaffected). Daily caps unchanged.
- `decide()` and `prompt_for()` accept a message whose `content` is `None` (it is treated as empty).

### Commands (`command_in`)

Before: any `!word` was a command. Now only words in `COMMAND_WORDS`, matched exactly and
case-insensitively: `help commands status health restart pause resume stop positions report proposal
apply revert plan refresh pending approve reject undo raise judgement inventory list spend history
forget add price`.

- Source of the list: Key 1.1.0's command handler (`key/discord_bot.py`), NineS (`!help`; it has no
  other typed commands), `!status` / `!pause` / `!resume` / `!restart` for Zapp, and the Zapp and Key
  words the coordinator added after the first build (`stop positions report proposal apply revert add
  price`). A new !command in any agent must be added here in all three copies.
- A named agent with an unknown `!word` ("Key, !important: buy milk") now gets an ordinary answer.
- An unnamed message that starts with any `!word` is still ignored (as every bare `!command` was), so a
  command missing from the list cannot cause three model calls.
- NineS's own handling of a command decision (show the help embeds) is unchanged.

### Log trimming and transcript size

- `remember()` counts the lines this process has written and calls `_trim_log()` on every 50th
  (`TRIM_EVERY`), instead of re-reading the whole log file for every message. The trim rule itself
  (cut to `LOG_KEEP` once the file exceeds `LOG_KEEP + 200`) is unchanged, so the file can now hold
  up to 49 more lines than before. The trimmed log is written to `roundtable_log.jsonl.tmp` in the same
  folder and swapped in with `os.replace()`, so a crash or a full disk mid-write cannot lose the log.
- `MEMORY_LINES` 40 -> 20, `MEMORY_CHARS` 7000 -> 3500. Over the character limit the oldest whole
  lines are dropped (before, the text was cut mid-line).
- `start_prompt()` shows the last `START_MEMORY_LINES` = 10 lines.

### Rolling out

The file must be copied byte-for-byte to Key (`key/roundtable.py`) and Zapp (`zapp/roundtable.py`) and
the three hashes compared, as `CLAUDE.md` says. That was not done here (this build only touches
`nines_v1.3.0`). Read against the new rules, the assertions in Key 1.1.0's
`tests/unit/test_roundtable.py` still hold, but that suite was not run with the new file.

## Fixes after the independent review

1. Today's section: link targets stripped, cap 4,000, cut on a line boundary (`compact_section`).
2. A message about tomorrow, a weekday or a date also gets that day's section (`mentioned_days`).
3. Unrecognised itineraries fall back to the 1.2.0 block and log once; more heading shapes; a body
   sentence that starts with a date is not a heading.
4. `_maybe_schedule_auto_evolve` needs a new chat turn; tested through the real `ask(remember=False)`.
5. `decide()` no longer raises on `content=None`.
6. `PLAIN_WORD_NAMES`: only "Key" (and "team") need a call-out; Zapp, NineS and Claudia match as whole
   words anywhere again, except as possessives.
7. `_trim_log` writes a temp file and `os.replace()`s it.

Also found and fixed while doing these: the first 1.3.0 build defined a second `_MONTHS` in
`services/trip.py`, replacing the month table `parse_date()` uses, so "Nov 13" or "13 November" in a
trip request would have raised. No test covered it. The duplicate is gone and
`test_date_parsing_for_trip_requests_still_works` now guards it.

## How it was verified

From `nines_v1.3.0`, with the `.venv-nines` virtualenv (Python 3.13):

    PYTHONPATH="$PWD" TRIUMVIRATE_SANDBOX=1 DRY_RUN=1 python -m pytest -q tests evals/heldout --import-mode=importlib -p no:cacheprovider

Result: **207 passed** (the 83 from 1.2.0, unedited, plus 124 new: 58 for A, 66 for B), run three
times in a row with the same result. The new tests are offline: a temp SQLite file, a fake model that
records calls, fixed dates, a temp folder for the roundtable log.

Not run: `debug_session.py` (it rewrites `DEBUG_REPORT.md` and was not checked for network use). Its
Phase 8 roundtable scenarios were read against the new rules and are reproduced in
`test_break_room_basics_are_unchanged`; run the real script on the PC before restarting. Nothing was
run against Discord, Claude or a real database. Key's and Zapp's own test suites were not run with the
new `roundtable.py`.

## Known limits

- Ordinary on-trip chat no longer sees the Google Maps links of itinerary places (they are stripped
  to make the day fit), so NineS can name the place but not repeat its link from the itinerary;
  `/itinerary show` and trip questions still carry them.
- A day mentioned only loosely ("this weekend", "next week", "in two days") adds nothing; a weekday
  name means that weekday's section on or after today.
- An unmarked line such as "Sat Nov 14: Museums" (short title, no closing full stop) is taken for a
  heading even if it was meant as body text.
- A leading "Key" is always a call-out, so "Key takeaways from today?" addresses Key, and "Team dinner
  was great" addresses everyone. Lower-case mid-sentence "so key, what now?" addresses nobody and
  becomes an open message; capitalise or use @key.
- "dressed to the nines" addresses NineS, and any mention of Claudia makes the three agents stay
  quiet (whole-word rule for names that are not ordinary words).
- "all three" and "you all" still address everyone as plain words ("all three options are bad").
- The history window before the first summary still slides (as instructed).
- The trim counter restarts with the process, so trimming happens on every 50th message since the
  last restart.
- `README.md` sections for 1.1.0 / 1.2.0 that say `roundtable.py` is unchanged describe those versions
  and were left as history. `docs/RELEASE_MANIFEST.json`, `docs/spec.json` and the other Triumvirate
  build records still describe 1.2.0.
