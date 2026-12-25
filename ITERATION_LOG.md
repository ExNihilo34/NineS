# NineS iteration log

One entry per iteration, newest last. Each iteration ships a tested version with at least one look upgrade
and one ease-of-use upgrade. Read the newest entry and "Ideas for next time" before starting the next one.

## 2.0.0 (2026-12-20)
- Goal: stop maintaining two diverged copies (GitHub 1.6.0+fixes, PC 1.6.2); make releases cheap.
- Did: three-way merge of both lines; version-free installer with automatic rollback; `VERSION` file; `OWNER_NAME`; private overlay for the fleet's shared files.
- Look upgrade: redrawn `/tracker` page (light/dark, larger buttons, plain wording, "Last sent" line).
- Ease-of-use upgrade: live tracking resumes by itself; plain-word error notices; `install_nines.py upgrade` and `status`.
- Tests: 608 passed.

## 2.1.0 (2026-12-20)
- Goal: answer "is NineS OK?" without reading logs; settle the open question of which phone sends the points.
- Did: `/health` card (free, no model call), `!status` in #break_room, device name stored per location point.
- Look upgrade: colour-coded check-up card with version and uptime footer.
- Ease-of-use upgrade: one command instead of the ops script; works from the shared channel too.
- Tests: 618 passed.

## 2.2.0 (2026-12-20)
- Goal: stop doing work nobody sees; make connecting a phone obvious.
- Did: no weather/rate lookups for OwnTracks points; two-minute pause after a failed weather lookup; voice warnings filtered from the log.
- Look upgrade: `/tracker` message rewritten in plain words.
- Ease-of-use upgrade: button that opens the location page.
- Tests: 626 passed.

## 2.3.0 (2026-12-20)
- Goal: NineS should notice a broken phone link itself instead of the owner finding out on a trip.
- Did: quiet-phone heads-up (once, daytime, automatic sources only) and a "back again" note; setting `phone_quiet_hours`.
- Look upgrade: `/settings view` as a grouped card.
- Ease-of-use upgrade: setting names and real defaults shown on the card; `off` accepted for the new setting.
- Tests: 636 passed.

## 2.4.0 (2026-12-20)
- Goal: the status report should answer "is it OK, and if not, what do I do" without reading logs.
- Did: verdict-first report, version and heartbeat age, per-install process detection, exit code.
- Look upgrade: coloured, aligned check list.
- Ease-of-use upgrade: "What to do" steps and `-Brief`.
- Tests: 643 passed.

## 2.5.0 (2026-12-20)
- Goal: future iterations should start from evidence, not guesses.
- Did: daily counters, a week summary on `/health`, the iteration brief tool.
- Look upgrade: bar chart of location points per day on the check-up card.
- Ease-of-use upgrade: failing commands and slow answers show up on `/health`.
- Tests: 652 passed.

## 2.6.0 (2026-12-20)
- Goal: act on the first iteration brief (log noise), and make sure a multi-version update is not missed.
- Did: /whatsnew, catch-up list, reconnects as one counted warning, honest start-up line.
- Look upgrade: what's-new as a card.
- Ease-of-use upgrade: /whatsnew for any version; automatic catch-up list.
- Tests: 659 passed.

## 2.7.0 (2026-12-20)
- Goal: answer "is NineS OK?" from the phone in one tap.
- Did: /status page fed by the same check-up as /health.
- Look upgrade: traffic-light status page.
- Ease-of-use upgrade: Status page button under /tracker; auto refresh.
- Tests: 666 passed. Browser check at 375x812: OK.

## 2.8.0 (2026-12-20)
- Goal: the first thing a person sees when they ask for help should be short.
- Did: start card, page buttons, command search.
- Look upgrade: one card with buttons instead of three walls of text.
- Ease-of-use upgrade: /help find:<word>.
- Tests: 671 passed.

## 2.9.0 (2026-12-20)
- Goal: finish the first set of ten: link the pages, make the installer explain itself.
- Did: page links, installer notes, README.
- Look upgrade: linked phone pages.
- Ease-of-use upgrade: plain-word notes before an install.
- Tests: 673 passed.
- Next ideas (for the weekly run, check `tools/iteration_brief.py` first): a second weather source if lookups keep failing; one shared database connection instead of one per call; `/health` button that opens the status page privately; a README screenshot of the two pages.

## 2.10.0 (2026-12-20)
- Goal: give NineS a real app on the iPhone, without an Apple developer account or a Mac build.
- Did: `/app` home-screen app with Here, Trips and Status; summary endpoint; icons; `/tracker` button.
- Look upgrade: app icon, bottom tab bar, gradient "Here" card, toasts.
- Ease-of-use upgrade: one icon instead of two links; check-in and briefing in one tap; trips visible on the phone for the first time.
- Tests: see the release run.
- Next ideas: add a trip note from the app; a "last briefing" card on Here; light-mode screenshot for the README.

## 2.11.0 (2026-12-20)
- Goal: the owner asked for two things: all of NineS's words from Oracle on the Mac mini, and digests enriched by the photos and videos taken with the phone, tied to time and place.
- Did: Oracle backend over an SSH tunnel with web lookups and a stand-in; phone photos from the Photos library, placed by GPS and NineS's trail, described by Oracle.
- Look upgrade: digests now arrive with a few of the day's own photos and a 📸 line; `/health` has an "Oracle and phone photos" section.
- Ease-of-use upgrade: nothing to do on the phone: photos flow in through iCloud, and Oracle needs no new app or account.
- Tests: see the release run.
- Next ideas: a `/photos` command (the moments of a day on request); photo moments on the app's Here tab; let Oracle look at a short video clip, not only its first frame.

## 3.0.0 (2026-12-23)
- Goal: a front door. 40 abilities, no use in a week, because everything had to be typed on Discord.
- Did: native desktop program on Qt Quick; desk link (local only, keyed); own map; offline view; Photon fallback for places.
- Look upgrade: a whole visual system, dark and light, from the app icon to the title bar.
- Ease-of-use upgrade: Ctrl+K, one-click everything, Start button when NineS is off.
- Tests: 736 passed.

## 3.1.0 (2026-12-23)
- Goal: use the new window like a person and fix what gets in the way.
- Did: readable opening hours; clean chat; better dates; a tool that drives the window.
- Look upgrade: frosted glass over maps, focus blur behind dialogs.
- Ease-of-use upgrade: "Open until 7 PM"; calendars that open where they should.
- Tests: 758 passed.

## 3.2.0 (2026-12-23)
- Looking back, trail playback, false GPS jumps removed, better offline trips.
- Tests: 771 passed.

## 3.3.0 (2026-12-23)
- Trip plans as a timeline; web searches in plain words; sourced plugs and voltage; a plan kept in Discord from the window.
- Tests: 783 passed.

## 3.4.0 (2026-12-23)
- Answers appear while they are written; Stop ends the work; made-up place codes removed.
- Tests: 790 passed.

## 3.5.0 (2026-12-23)
- Living sky, taxi card from map data only, QR code for the phone, stricter learning.
- Tests: 803 passed.

## 3.6.0 (2026-12-23)
- Emergency numbers from two agreeing lists, real hospitals first, photo page, nearest places no longer missed on the free map.
- Tests: 810 passed.

## 3.7.0 (2026-12-23)
- "Get ready" list per trip, Nearby ideas by the hour, an honest "open now" on the free map.
- Tests: 815 passed.

## 3.8.0 (2026-12-23)
- Message center in the desktop program, Windows notifications, an icon near the clock.
- Tests: 820 passed.

## 3.9.0 (2026-12-23)
- Hour-by-hour weather with a plain sentence, also in chat and briefings; a welcome for the first start.
- Tests: 824 passed.

## 3.10.0 (2026-12-23)
- Exchange rate over three months, full keyboard use, better contrast in the light look, Discord optional in the check-up.
- Tests: 828 passed.

## 3.11.0 (2026-12-23)
- `/trip ready` on Discord, the greeting goes by the traveler's clock, an invented traveler for pictures and trying out.
- Tests: 831 passed.

## 3.12.0 (2026-12-23)
- The window opens with the last Today screen, an entrance animation; sound, pasting and saving tried for real.
- Tests: 834 passed.

## 3.13.0 (2026-12-23)
- "What to expect" from five years of weather records, on the desktop, in `/trip show` and for the planner; new scroll bars; gold in the light look.
- Tests: 844 passed.

## 3.14.0 (2026-12-23)
- The emergency number and address at once, also while NineS is off; hints beside their icons in a narrow window.
- Tests: 847 passed.

## 3.15.0 (2026-12-23)
- Journal, stops and trail player on the clock of the place.
- Tests: 854 passed.

## 3.15.1 (2026-12-23)
- The restart loop no longer waits for the ssh connection NineS leaves behind (a crash or /restart could keep NineS off since 2.11.0).
- Tests: 856 passed.

## 3.15.2 (2026-12-23)
- First steps know a phone that was quiet today; the health page knows about refused photos.
- Tests: 860 passed.

## 4.0.0 (2026-12-24)
- Goal: one place for where am I, what is around me, and what do you think of it.
- Look upgrade: a full-window map with a glass panel; labeled navigation; answers as plain text.
- Ease-of-use upgrade: one box for finding and asking; Esc always goes one step back.
- Tests: 866 passed.

## 4.1.0 (2026-12-24)
- Goal: see a day, not a page of cards.
- Look upgrade: numbered stops joined on a full-window map; countdown list on a world map; the timeline's colors work.
- Ease-of-use upgrade: one click opens a day's route; days and preparations side by side on wide screens.
- Tests: 868 passed.

## 4.2.0 (2026-12-24)
- Goal: what you find stays found.
- Look upgrade: a list grouped by where you will need it, gold pins on every map of the first screen.
- Ease-of-use upgrade: kept places come up by themselves when you are close, and go into the plan of a trip.
- Tests: 880 passed.

## 4.3.0 (2026-12-24)
- Goal: a journal you can read as days, and correct.
- Look upgrade: one line of time with numbered stops and golden notes, and the day's walk on a map that follows.
- Ease-of-use upgrade: change, take out, undo; the calendar leads into the days.
- Tests: 887 passed.

## 4.4.0 (2026-12-24)
- Goal: the toolkit in your hand, not in a menu.
- Look upgrade: a list with live facts, one large phrase card, help on the map.
- Ease-of-use upgrade: phrases stay and play without internet; show it big.
- Tests: 893 passed.

## 4.5.0 (2026-12-24)
- Goal: the day you are on, first.
- Look upgrade: the day as a line of stops, the next one in gold, on the panel and on the map.
- Ease-of-use upgrade: one click from the first screen to the way there; the trip in your calendar.
- Tests: 898 passed.

## 4.6.0 (2026-12-24)
- Goal: what is booked, on the day it happens.
- Look upgrade: bookings as coloured lines with their code, on the day and on the first screen.
- Ease-of-use upgrade: paste instead of typing; the code one click away.
- Tests: 920 passed.

## 4.7.0 (2026-12-24)
- Goal: no waiting for what was already found.
- Look upgrade: the age of an answer in one calm line; last searches as a list instead of an empty page.
- Ease-of-use upgrade: repeated searches show in about a second or less, and work offline.
- Tests: 928 passed.

## 4.8.0 (2026-12-24)
- Goal: an answer and the map say the same thing.
- Look upgrade: numbered names under an answer, the same numbers on the map, one card for the chosen place.
- Ease-of-use upgrade: directions and Keep straight from an answer.
- Tests: 935 passed.

## 4.9.0 (2026-12-24)
- Goal: know what is left for today.
- Look upgrade: one large sum, one bar in six fixed colours, days as headings.
- Ease-of-use upgrade: one line instead of a form.
- Tests: 973 passed.

## 5.0.0 (2026-12-24)
- Goal: find anything again without knowing where it is.
- Look upgrade: a search list with headings, two lines per hit and the day at the right.
- Ease-of-use upgrade: one box instead of three pages.
- Tests: 991 passed.

## 5.1.0 (2026-12-24)
- Goal: never wait for a note and never lose one.
- Look upgrade: the last stops as buttons with their hour instead of two empty fields.
- Ease-of-use upgrade: drafts, and one click for "back then, over there".
- Tests: 995 passed.

## 5.2.0 (2026-12-24)
- Goal: readable from farther away.
- Look upgrade: the whole window in four sizes.
- Ease-of-use upgrade: one choice in the settings instead of a Windows-wide change.
- Tests: 1006 passed.

## 5.3.0 (2026-12-24)
- Goal: the trip in your pocket.
- Look upgrade: the phone page in the look of the desktop program.
- Ease-of-use upgrade: plan, costs and notes on the phone, with or without a signal.
- Tests: 1019 passed.

## 5.4.0 (2026-12-24)
- Goal: the right words at the counter.
- Look upgrade: large phrases with their sound, a card to show across a counter.
- Ease-of-use upgrade: the phrasebook on the phone, without a signal.
- Tests: 1021 passed.

## 5.5.0 (2026-12-24)
- Goal: the plan belongs to the traveler.
- Look upgrade: a picked stop lights up and shows what can be done with it.
- Ease-of-use upgrade: move, take out and put in, at once, with Undo.
- Tests: 1034 passed.

## 5.6.0 (2026-12-24)
- Goal: something is left of a trip when it is over.
- Look upgrade: a trip as one sentence and a line of days, with each day's way on the map; a printed page with a light map.
- Ease-of-use upgrade: a trip that is over opens with what happened, not with a packing list.
- Tests: 1047 passed.

## 5.7.0 (2026-12-24)
- Goal: the phone answers the question one has on the street.
- Look upgrade: a row of round buttons and a quiet list with gold stars, in the colors of the desktop's map.
- Ease-of-use upgrade: from three steps in Discord to one tap; kept places in the pocket.
- Tests: 1050 passed.

## 5.8.0 (2026-12-24)
- Goal: find and change any setting in two clicks.
- Look upgrade: one calm list with the state on the right, no boxes inside boxes.
- Ease-of-use upgrade: the state of everything at a glance; settings in Ctrl+K.
- Tests: 1053 passed.

## 5.9.0 (2026-12-24)
- Goal: the day and the money where the traveler already is.
- Look upgrade: compact cards with one marked next step and a bar for the budget.
- Ease-of-use upgrade: a cost in one plain sentence.
- Tests: 1083 passed.

## 5.10.0 (2026-12-24)
- Goal: never ask for what NineS knows.
- Look upgrade: the empty tools have something to click; the running trip stands out.
- Ease-of-use upgrade: a taxi card in one click.
- Tests: 1088 passed.

## 5.11.0 (2026-12-24)
- Goal: use the width of a wide screen, and no blank map after a jump.
- Look upgrade: no empty half on any page.
- Ease-of-use upgrade: the map answers "where" on the same page.
- Tests: 1092 passed.

## 5.12.0 (2026-12-24)
- Goal: nobody is left in front of an empty panel.
- Look upgrade: no blank pages, no repeated red messages.
- Ease-of-use upgrade: each page says the next step.
- Tests: 1095 passed.

## 5.12.1 (2026-12-24)
- Goal: the release can be built from a fresh copy.
- Tests: 1096 passed.

## 5.13.0 (2026-12-24)
- Goal: a phone is connected without looking anything up.
- Look upgrade: steps and code on one calm page.
- Ease-of-use upgrade: no box over the instructions, and private codes hide by themselves.
- Tests: 1097 passed.

