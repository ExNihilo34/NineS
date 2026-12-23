## In short
In an emergency the page used to wait for the hospital search (five seconds and more) before it showed the number to call. NineS knew the number all along.

## What changed, file by file
- `desktop/qml/pages/Toolkit.qml`: the number and the address come from what the window already has; hospitals and pharmacies have their own waiting card. Without NineS running, the number still shows and the search buttons are off.
- `desktop/saved.py`: the saved data also knows the country's number (from the two public lists of 3.6.0). A country the lists disagree about shows the advice to ask instead of a number.
- `desktop/qml/Main.qml`: in a narrow window the hint stands to the right of its icon.
- `desktop/qml/pages/LookBack.qml`: the farthest stop is named once.

## Checked
- With the invented traveler: number on screen 0.3 s after the click; with NineS stopped as well.
- Dialogs, looking back and the stops in a small window (1000 x 680).
- 847 passed.

## Iteration log entry
- The emergency number and address at once, also while NineS is off; hints beside their icons in a narrow window.
- Tests: 847 passed.
