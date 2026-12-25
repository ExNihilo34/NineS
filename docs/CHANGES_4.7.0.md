## In short
A search made before answers at once, and still answers when the free map services are busy or the internet is gone.

## What it was like
The free place services needed 9 to 13 seconds in earlier measurements and often refused. Each search showed grey lines until then, even for the question asked ten minutes ago, and without internet there was nothing at all.

## Two layouts, one task
The task: "The same café list again, now, on a bad connection." One layout kept the waiting lines and offered "Show the last answer" as a button. The other shows the last answer at once with a line above it that says how old it is and that a new one is coming. The second was chosen: no click, no waiting. The price is that the list can change under your eyes once; the chosen place stays chosen and the map does not move.

## What changed, file by file
- `services/finds.py` (new): the last 60 answers for 30 days, in `data/finds.json`. An answer counts for the same words within 500 meters. Distances, order and "open now" are worked out anew; hours known from a better service are not lost to one that has none.
- `services/desk.py`: `nearby` remembers, `nearby_last` recalls, `finds` lists and forgets.
- `desktop/saved.py`: searches work while NineS is off.
- `desktop/qml/pages/Finds.qml`: the line with the age, the list of last searches, old pins no longer stay on the map when a new search fails.
- `services/zones.py`: `clock`.

## Checked
- By hand on invented data with real map services: a slow service (held for 5 seconds), a failing service, NineS off; dark and light at 960 x 640, dark at 1340 x 880.
- 928 passed.

## Iteration log entry
- Goal: no waiting for what was already found.
- Look upgrade: the age of an answer in one calm line; last searches as a list instead of an empty page.
- Ease-of-use upgrade: repeated searches show in about a second or less, and work offline.
- Tests: 928 passed.
