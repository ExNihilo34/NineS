## In short
The first minutes with a new, empty NineS, and a NineS that is off, now explain themselves.

## What it was like
The window was opened with an empty folder, once with NineS off and once with it on. With NineS off, the first page said "One moment…" for as long as one looked at it. Trips and Journal were empty panels without a word. On each page the message "NineS isn't running" popped up again, under a red line that said the same. *Money* had no first currency and turned 100 USD into 100 USD. The check-up pointed to a Discord command, also for someone who has no Discord.

## Two layouts, one task
The task: "I have just installed this. What now?" One way is a separate welcome window over everything. The other lets each page say in its own place what belongs there and what is missing. The second was chosen: there is nothing to click away, and the pages are already learned while reading. The price: no single place that lists all steps while NineS is off. Once it runs, the "Three steps to start" on the first page do that, as before.

## What changed, file by file
- `Glance.qml`: "Nothing saved yet" and the next step, without the two grey buttons.
- `Trips.qml`, `Journal.qml`: a line that says what will stand there.
- `Toolkit.qml`: each tool that needs NineS says so; the phrasebook works without it. Euros until the money of the place is known.
- `Main.qml`: no pop-up for what the red line already says.
- `services/checkup.py`: names the place in the window first, then the Discord command.

## Checked
- All five pages on an empty folder: NineS off in dark and light, NineS on in dark.
- 2 new tests.
- 1095 passed.

## Iteration log entry
- Goal: nobody is left in front of an empty panel.
- Look upgrade: no blank pages, no repeated red messages.
- Ease-of-use upgrade: each page says the next step.
- Tests: 1095 passed.
