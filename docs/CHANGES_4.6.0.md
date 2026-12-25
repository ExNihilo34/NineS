## In short
A trip knows what is booked: flights, stays, tables and tickets, pasted from a confirmation and checked before they are kept.

## What it was like
Bookings lived in the mail. A trip had free notes at most, so the plan could send you to a museum while your train left, and the booking code had to be searched for at the counter.

## Two layouts, one task
The task: "Find the hotel's booking code on the way there." One layout had a tab "Bookings" beside Days, Get ready and Good to know. The other puts them into the days themselves. The second was chosen: the code is where the day is, and the first screen can show it without another page. The price is that the plan starts a little lower; with more than four bookings the list folds.

## What changed, file by file
- `services/bookings.py` (new): the form of a booking, the order to the language model, and `read`, which drops every code and time that does not stand in the pasted text. Card numbers are blanked first.
- `services/trip.py`: `bookings` in a trip; the planner and the chat get days, times and places, never the codes.
- `services/agent.py`: `read_booking`, counted in the chat budget; bookings in the offline pack.
- `services/today.py`: today's bookings; in the calendar file they have their real times, in the clock of the place.
- `services/desk.py`: `booking_read` (keeps nothing), `booking_save`, `booking_remove`.
- `desktop/qml/pages/Bookings.qml` (new), used in Trips and on the first screen. Trips opens on the day it is at the place.

## Checked
- By hand on invented data, with a stand-in for the language model: paste two trains, check, keep; change, take out, bring back; type one in. Dark and light, 960 x 640 and 1340 x 880. How well a real model reads real confirmations was not judged; that is why everything is shown first.
- 920 passed.

## Iteration log entry
- Goal: what is booked, on the day it happens.
- Look upgrade: bookings as coloured lines with their code, on the day and on the first screen.
- Ease-of-use upgrade: paste instead of typing; the code one click away.
- Tests: 920 passed.
