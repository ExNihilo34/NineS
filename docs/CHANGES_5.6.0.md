## In short
A trip can be looked back on, day by day, and kept as a booklet.

## What it was like
When a trip was over, its page still showed the plan and a list of things to pack. What had really happened was spread over three places: the way in the Journal, one day at a time, the costs under Money, the ticks in the plan. The only thing to take away was a calendar file.

## Two layouts, one task
The task: "What did we do in Lisbon, and can I send it to my sister?" One way was a page of its own with a large picture of the map at the top, followed by figures in boxes. The other is a part of the trip, beside Days and Money: one sentence with the numbers, then the days on a line, while the map that is there anyway shows the way. The second was chosen. The map stays in view the whole time, a picked day changes it at once, and nothing has to be learned. The price: on a small window two days fit at a time. The large picture lives on in the booklet, where a page has room for it.

## What changed, file by file
- `services/story.py`, new: cuts the saved way, stops, notes, costs and ticks into the days of the trip, by the clock there. Counted and quoted, no model is asked.
- `services/desk.py`: `trip_story`.
- `desktop/qml/pages/Story.qml`, new: the sentence, the days, the button for the booklet. `Trips.qml` shows it as "So far" or "How it went"; a trip that is over opens with it, and no longer offers "Get ready".
- `desktop/book.py`, new: the PDF. Qt writes it, no other program is needed. The map is always drawn light, for paper, and names OpenStreetMap. The file gets its name only when it is whole.
- `docs/PHONE_API.md`, new: everything a phone may ask, for the iPhone page and any other app. `tests/unit/test_phone_contract.py` holds NineS to it. Nothing about the interface itself changed.

## Checked
- By clicking through the window on invented data: a running trip at 1340 x 880 dark, 960 x 580 light and 3440 x 1421 dark, and a trip that ended three days ago.
- The booklet was opened and looked at: one page and three pages, with the map, and once without map pictures.
- 10 new tests in the engine and 3 for the booklet, which run in the desktop's own Python and passed there.
- Not tried: the Windows window that asks where to save, a trip of more than four days, printing.
- 1047 passed.

## Iteration log entry
- Goal: something is left of a trip when it is over.
- Look upgrade: a trip as one sentence and a line of days, with each day's way on the map; a printed page with a light map.
- Ease-of-use upgrade: a trip that is over opens with what happened, not with a packing list.
- Tests: 1047 passed.
