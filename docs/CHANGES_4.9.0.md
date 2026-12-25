## In short
A trip keeps what it costs: one typed line per cost, a budget, and what is left for each day.

## What it was like
The Toolkit could convert an amount and then forgot it. What a trip cost was in a notes app, in three currencies.

## Two layouts, one task
The task: "I just paid 12.50 for lunch, how much is left for today?" One layout had a form with fields for amount, currency, kind and day. The other has one line to type into, with the answer right below it. The second was chosen: four fields became one, and corrections are a click on the entry. The price is that the kind is a guess from the words, so it can be wrong until corrected; the line under the box says so.

## What changed, file by file
- `services/spending.py` (new): reads a line without a language model (`12,50`, `1.200`, `¥1200`, `$20`, `20 CHF`), sums, budget, days, table. A cost without an exchange rate is shown and counted as missing, never as zero.
- `services/trip.py`: `spent` and `budget` in a trip. The chat gets the sums, not the list.
- `services/desk.py`: `spent_add`, `spent_save`, `spent_remove`, `spent_budget`, `spent_table`. The countdown of a trip now follows the calendar of the place, not of this PC.
- `desktop/qml/pages/Spending.qml` (new), in Trips and beside the days on a wide window; one line on the first screen.
- "Get ready 5/14" became "Ready 5/14" to make room for Money; in a narrow window "Good to know" is called "Tips".

## Checked
- By hand on invented data with the real exchange rate: write down, change, take out, bring back, budget. Light at 960 x 640 and 1340 x 880, dark at 3440 x 1440. The save dialog for the table was not driven.
- 973 passed.

## Iteration log entry
- Goal: know what is left for today.
- Look upgrade: one large sum, one bar in six fixed colours, days as headings.
- Ease-of-use upgrade: one line instead of a form.
- Tests: 973 passed.
