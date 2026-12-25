## In short
A trip's plan can be changed by hand, with one Undo.

## What it was like
The only way to move a museum from Friday to Saturday was to write "move the museum" and wait about a minute for the whole plan to be written again, with other things changed along the way. A place found in a search could be kept, but not put on a day.

## Two layouts, one task
The task: "The tile museum goes to Saturday morning." One way was a page for editing, with all days as columns and stops to drag. The other keeps the day as it is read, and a picked stop shows three buttons: Directions, Move, Take out. The second was chosen. Columns need a wide window and a mouse, and most changes are one stop. The price: rearranging a whole week takes more clicks than dragging would. "Change it" in words is still there for that.

## What changed, file by file
- `services/plan_edit.py`, new: puts a place in, moves it, takes it out. Only the lines concerned change. What was written about a place goes along with it; a sentence that names two places stays, and the name in it loses its pin.
- `services/desk.py`: `trip_days`, `trip_put`, `trip_move`, `trip_out`, `trip_hand_undo`. The tick "been there" moves with the stop. Undo is refused when the plan has changed since, so it can never throw away a newer plan. "Earlier plan" (before the last rewrite) is untouched by all this.
- `services/trip.py`: a place put in by hand is remembered with the trip, so a later rewrite knows it.
- `services/shapes.py`: the line that opens a time of day is recognized in one place, for reading and for changing.
- `desktop/qml/pages/PutIn.qml`, new: which day, and when. It names the coming day whose stops are closest.
- `desktop/qml/pages/PlanDay.qml`, `Trips.qml`, `Finds.qml`, `Kept.qml`: the buttons.
- A click on a stop used to show it on the map only. It still does, and the buttons appear below it.

## Checked
- By clicking through the window on invented data: move, take out, undo, put a kept place in, at 1340 x 880 dark and 960 x 580 light.
- 13 new tests, among them plans written in the other known styles.
- Not tried: dragging, which does not exist, and a plan of a real trip.
- 1034 passed.

## Iteration log entry
- Goal: the plan belongs to the traveler.
- Look upgrade: a picked stop lights up and shows what can be done with it.
- Ease-of-use upgrade: move, take out and put in, at once, with Undo.
- Tests: 1034 passed.
