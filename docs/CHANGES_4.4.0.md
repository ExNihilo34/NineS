## In short
The toolkit became a list that answers at a glance, with the chosen tool beside it, and "Say it" became a phrasebook that keeps what it learned.

## What it was like
Seven tools hid behind a row of buttons above a stack of boxes. A translation was gone when you asked for the next one, came as a page of text, and needed the internet and a wait every time. Hospitals were two lists of names without a map.

## Two layouts, one task
The task: "Ask a waiter for the check in Portuguese." With the row of buttons and one column: open Say it, type, wait, read the answer for the words that matter. With a list, a book and one large card: open Say it, click "The check, please", hear or show it. The second needs no typing and no internet the second time. The price: on a small window the list shrinks to icons, whose names show on hover, on focus and to screen readers.

## What changed, file by file
- `services/phrases.py` (new): the phrasebook in `data/phrases.json`, sounds in `data/phrases/`. A file that cannot be read is never written over; a phrase taken out can come back.
- `services/agent.py`: `write_phrases` asks for sentences as data (words, sound, one tip) and is counted in the chat budget. Nothing about the traveler is sent, only the sentence and the country. The offline pack lists the phrases. `/phrase` on Discord is as before.
- `services/desk.py`: `phrases`, `phrase`, `phrase_essentials`, `phrase_sound`, `phrase_drop`, `phrase_restore`. A phrase in the book is answered from the book.
- `desktop/qml/pages/Toolkit.qml`: rebuilt. `desktop/saved.py`: the book and its sounds work while NineS is off.

## Checked
- By hand on invented data, with a stand-in for the language model: translate, twelve essentials, take out, bring back, hear, show big, taxi card, hospital on the map, rates; dark and light; 960 x 640, 1340 x 880, 3440 x 1440. The quality of real translations was not judged.
- 893 passed.

## Iteration log entry
- Goal: the toolkit in your hand, not in a menu.
- Look upgrade: a list with live facts, one large phrase card, help on the map.
- Ease-of-use upgrade: phrases stay and play without internet; show it big.
- Tests: 893 passed.
