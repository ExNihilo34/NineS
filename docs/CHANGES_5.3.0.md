## In short
The iPhone app shows today's plan and takes costs and notes, with or without a signal.

## What it was like
The page on the phone knew the place and a list of trips. The plan, the bookings and the costs were on the PC at home, which is no help in front of a museum. Without a signal the app did not open at all.

## Two layouts, one task
The task: "I left the viewpoint. Where next, and write down the coffee." One way was a new page "Today" next to Here, Trips and Status. The other put the plan on the first screen and one + button in the bar at the bottom. The second was chosen: the next stop is there when the app opens, and writing something down is one tap from every page. The price is that "Brief me", "Check in" and "Live" became smaller, side by side.

## What changed, file by file
- `services/phone.py` (new): the only four things the page may do: look, write down a cost, a note, a seen stop. The desktop's own link stays on the PC. Every item has a key, so an item sent twice is written once. What arrives late gets the day and the stop it was written at.
- `web/server.py`: `/api/app/cost`, `note` and `been`, only with the private link in the header, at most 60 a minute and 24 KB each; `/app/worker.js`; the page now comes with a rule that nothing from elsewhere may run in it.
- `web/templates/app.html`: new. Same colors as the desktop program, larger letters, drawn icons instead of emoji, nothing smaller than a fingertip.
- `web/static/app-worker.js` (new): keeps the empty page on the phone. With a signal the page always comes from NineS, so a new version is there at the next opening.
- `services/desk.py`: a note written at an earlier stop can carry its own time.
- Removed: the four boxes with weather, rate, emergency number and GPS accuracy that only filled after a check-in. The first three are now there at once; the accuracy stands behind the place after a check-in.

## What the phone never gets
Where you are as coordinates, booking codes and booking notes. They stay in the desktop program.

## Checked
- In a phone-sized browser on invented data, 430 x 932 and 375 x 667, dark and light: opening, ticking, a cost, a note with stars, no connection at all, an answer lost on the way, sending later, an unreadable cost with "Change", forgetting the link.
- A phone that still had the page of 3.15.2 got the new one at the next opening.
- Not tried: a real iPhone. The browser was Chrome in phone size, not Safari.
- 1019 passed.

## Iteration log entry
- Goal: the trip in your pocket.
- Look upgrade: the phone page in the look of the desktop program.
- Ease-of-use upgrade: plan, costs and notes on the phone, with or without a signal.
- Tests: 1019 passed.
