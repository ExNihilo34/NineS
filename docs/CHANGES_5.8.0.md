## In short
The NineS page became a list that shows how each thing stands, with one part open beside it.

## What it was like
Five tabs, and under Settings one long column of eight boxes. To change how long NineS waits before a briefing one scrolled past the looks of the window, the phone and the searches. Nothing on the way said what was set.

## Two layouts, one task
The task: "How far does a search look? Make it a mile." One way kept the long page and added a search field on top. The other is a list on the left, as in the Toolkit, with one part on the right. The list was chosen: it answers the first half of the question before anything is opened ("Searches, 0.75 miles"), and the page keeps the shape of the pages next to it. The search went into Ctrl+K, which exists already. The price: in a narrow window the list shows only its pictures, with the names on hover and for a screen reader.

## What changed, file by file
- `desktop/qml/pages/Nines.qml`: the list. A new group of settings in the engine gets its line without a change here.
- `desktop/qml/pages/Settings.qml`, `Engine.qml`: show one part. The boxes around the boxes are gone; a thin line divides two settings.
- `desktop/qml/pages/Palette.qml`: settings by name, and what one is set to.
- The page opens on Health. It opened on Settings; the state of NineS is what one looks for more often.

## Checked
- The window on invented data at 1340 x 880 dark and light, 960 x 580 dark: every part, a setting opened with Ctrl+K, the phone links. No complaint from Qt.
- 3 new tests, and the test that opens every page now opens every part.
- The number of tests in the notes for 5.6.0 and 5.7.0 was corrected.
- 1053 passed.

## Iteration log entry
- Goal: find and change any setting in two clicks.
- Look upgrade: one calm list with the state on the right, no boxes inside boxes.
- Ease-of-use upgrade: the state of everything at a glance; settings in Ctrl+K.
- Tests: 1053 passed.
