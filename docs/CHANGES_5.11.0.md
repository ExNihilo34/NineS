## In short
A very wide window uses its width. After a jump the map is complete when it lands.

## What it was like
At 3440×1440 the Toolkit and the NineS page stood on the left, with an empty half beside them. *Looking back* stretched six numbers across the whole width.

When the map flew to another place it asked for the pictures of every level it passed on the way. They stood in line before the ones for the place it landed on, which came last.

## Two layouts, one task
The task on a very wide screen: "Where did I spend my time, and where is that?" One way keeps the numbers in the middle and leaves the edges empty, which is calm. The other puts the map beside them. The second was chosen: the answer to "where" is a click away on the same page, where it was a different page before. The price: the numbers stand closer together.

## What changed, file by file
- `Journal.qml`, `LookBack.qml`: from 1900 wide on, the places with the most time are numbered pins on the map beside the numbers.
- `Toolkit.qml`: from 1900 wide on, the map stays beside every tool. For *Before a trip* and *Report on a place* it shows your trips, and a click on one fills it in.
- `Nines.qml`: as many parts beside the chosen one as have room.
- `desktop/mapview.py`, `TileMap.qml`: a flight asks for the pictures of the place it lands on as it starts, and for nothing on the way. This also spares the free map servers.
- `README.md`, `docs/pictures/`: new pictures, three more of the window and one of the phone page.

## Checked
- Four jumps between cities in a 2560×1300 window, with the pictures already on disk, two rounds each. Before: 120 to 280 pictures, the last one 1.1 to 6.1 seconds after the click. Now: 60 to 135 pictures, the last one after 0.1 to 1.0 seconds. A place seen for the very first time took 3.3 seconds, which is the time of the map server.
- Every page at 3440×1440 dark and three at 2560×1300 light, with an invented traveler.
- 3 new tests.
- 1092 passed.

## Iteration log entry
- Goal: use the width of a wide screen, and no blank map after a jump.
- Look upgrade: no empty half on any page.
- Ease-of-use upgrade: the map answers "where" on the same page.
- Tests: 1092 passed.
