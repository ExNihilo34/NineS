## In short
Places named in an answer are numbered under it and on the map beside it, with directions and Keep one click away.

## What it was like
The best answers named three cafés and left the map empty. To see which one was close, each link had to be opened in the browser.

## Two layouts, one task
The task: "Of the cafés it just named, which is the nearest, and take me there." One layout turned the names inside the text into buttons that move the map. The other keeps the text as it is and puts numbered names below it, the same numbers as on the map. The second was chosen: the text stays readable, the names can be reached with the Tab key, and number and pin are matched at a glance. The price is one or two extra lines under such an answer.

## What changed, file by file
- `services/mentions.py` (new): which of the looked-up places an answer names, by its link or its whole name, never guessed from the words alone. The last 80 such answers are in `data/mentions.json`; "Start fresh" empties it. Opening hours are worked out when the answer is read.
- `services/agent.py`: gives the looked-up places of an ordinary answer. #break_room never does.
- `services/desk.py`, `desktop/saved.py`: places with every answer, also while NineS is off.
- `services/finds.py`: `nearby_dict` moved here from `desk.py`, so that both can use it.
- `desktop/qml/pages/Talk.qml`, `Here.qml`, `NineS/Chip.qml`: the numbers, the pins, the card.

## Checked
- By hand on invented data, with real map places and a stand-in for the language model: ask, pick a name, keep it, take it off, back to the search and to the first screen. Light at 960 x 640, dark at 1340 x 880 and 3440 x 1440 with the conversation beside the first screen.
- 935 passed.

## Iteration log entry
- Goal: an answer and the map say the same thing.
- Look upgrade: numbered names under an answer, the same numbers on the map, one card for the chosen place.
- Ease-of-use upgrade: directions and Keep straight from an answer.
- Tests: 935 passed.
