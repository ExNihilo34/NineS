## In short
The iPhone page finds what is around, and carries the kept places.

## What it was like
On the street the page could tell where the next stop of the plan was, and nothing else. For a coffee or a restroom one had to open Discord, type `/nearby`, and wait for a message. The places kept on the PC were not on the phone at all.

## Two layouts, one task
The task: "I need a restroom now." One way was a tab of its own for searching, with a field and a map. The other is a row of buttons on the first screen, under the name of the place. The second was chosen: one tap instead of three, and no fifth tab. A map was left out, because Maps opens with one touch and shows the way as well. The price: today's plan begins a little lower on a small phone.

## What changed, file by file
- `services/phone.py`: `near` (no model is asked) and `keep`. The kept places come along with the first screen.
- `services/desk.py`: `nearby` can look around a given spot. The spot of a search is not saved as the traveler's location.
- `web/server.py`: the two new addresses, behind the same private link and the same limits.
- `web/templates/app.html`: the row, the list, the star. A star touched without a signal counts at once and is sent later, like a cost or a note.
- `docs/PHONE_API.md`, `tests/unit/test_phone_contract.py`: both described and held to.

## Checked
- In a phone-sized Chrome with invented data and the real map service, 430 x 932 dark and 375 x 667 light: coffee, pharmacy, a typed word, keep, take off without a signal and send later, and with the location refused. When the map service was busy the page said so.
- No button under 44 points, nothing wider than the screen.
- 3 new tests. The test of the restart loop read its log while Windows was writing it and stopped on that once; it now looks again a moment later.
- Not tried: a real iPhone.
- 1050 passed.

## Iteration log entry
- Goal: the phone answers the question one has on the street.
- Look upgrade: a row of round buttons and a quiet list with gold stars, in the colors of the desktop's map.
- Ease-of-use upgrade: from three steps in Discord to one tap; kept places in the pocket.
- Tests: 1050 passed.
