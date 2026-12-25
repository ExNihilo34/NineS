## In short
The tools offer what your trips already say. The taxi card leads to the address in the booking.

## What it was like
The hotel stood in the trip with its address, and the Taxi card asked for "Hotel and city, or its address" as if it had never heard of it. The same with *Before a trip* and *Report on a place*.

Going through the window like a first-time user showed three more things: a trip on its second day was "-1 days" away, the line that says what NineS is doing while it writes a plan pushed the buttons beside it out of the panel, and a plan that came out the same as before was shown in full, in red.

## Two layouts, one task
The task: "Show the driver where my hotel is." One way fills the field with the booked hotel as soon as the tool opens. The other shows booked hotels as buttons under the field. The second was chosen: with two hotels in one trip the first would guess, and a guess is the wrong door. The price: one click.

## What changed, file by file
- `services/desk.py`: a card for a booking. Its address decides. A booking without an address is looked up by its name, but only within 12 km of the trip. If the map does not know it, NineS says so and asks for the address.
- `services/agent.py`: the card takes the hotel's name from the booking and refuses a hit that is too far away, before anything is saved.
- `Toolkit.qml`: "In your bookings", "Your trips", "Where you are going". The card shows what the booking says beside what the map says. "Show it big" stands right under the address.
- `Trips.qml`: "Now" for a trip that is going on, and the line under the title counts it on its own.
- `Thinking.qml`: a long line wraps.

## Checked
- The first version of this run looked the hotel up by its name and found one of the same name in another town, 15 miles away. That is why the address decides now. The tests hold on to it.
- In the window with an invented traveler: one click to the right square in Lisbon, at 1340×880 dark and 960×580 light. A new trip written from start to end, edited, removed and brought back.
- 5 new tests.
- 1088 passed.

## Iteration log entry
- Goal: never ask for what NineS knows.
- Look upgrade: the empty tools have something to click; the running trip stands out.
- Ease-of-use upgrade: a taxi card in one click.
- Tests: 1088 passed.
