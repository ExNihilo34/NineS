## In short
The phrasebook is on the iPhone and works without a signal.

## What it was like
The phrasebook lived in the desktop program. At the counter of a pharmacy it was at home.

## Two layouts, one task
The task: "Show the waiter that you want to pay." One way kept Status in the bar and put phrases behind Trips, two taps away. The other gave phrases the place in the bar and made the light at the top right the way to Status. The second was chosen: a phrase is needed while somebody waits, the status is looked at once a week. The price is that people who know the old page have to find Status again; the note says where it went.

## What changed, file by file
- `services/phone.py`: `book` (the whole phrasebook, to be kept on the phone) and `say` (one new sentence, or the twelve essentials; one at a time). A sentence already in the book is not asked again.
- `web/server.py`: `/api/app/phrases` and `/api/app/say`, with the private link like everything else.
- `web/templates/app.html`: the page "Say it" with a country, one line that searches the book and translates, and a card that shows the words large. The iPhone's own voice reads them, so it needs no signal; where the phone has no voice for a language, the button is not shown.
- Opening the app fetches the book in the background, so it is there before it is needed.
- "Forget this link" also removes the book from the phone.

## Checked
- In a phone-sized browser on invented data, 430 x 932 and 375 x 667, dark and light: reading, searching, writing a new sentence, the twelve essentials for a second country, everything again without a connection.
- The sentences came from a stand-in for the language model, so their quality was not judged.
- Not tried: a real iPhone and its voices.
- 1021 passed.

## Iteration log entry
- Goal: the right words at the counter.
- Look upgrade: large phrases with their sound, a card to show across a counter.
- Ease-of-use upgrade: the phrasebook on the phone, without a signal.
- Tests: 1021 passed.
