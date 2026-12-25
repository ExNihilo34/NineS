## In short
Today's plan, costs and the search over everything work on Discord.

## What it was like
The plan with its next stop, the costs and the search were in the window and partly on the phone page. On Discord, where NineS is used most on the way, a cost could not be written down at all, and "what is next today?" went to a language model.

A mistake turned up on the way: "1500 yen ramen" was written down as 1500 of the local money. Codes and signs were known (JPY, ¥), names were not.

## Two layouts, one task
The task: "What is next, and how do I get there?" One way was a card with every stop in full, times and notes. The other is a card with one line for each stop, the next one in bold with its way, and a button to go there. The second was chosen: it fits on a phone without scrolling, and the button is where the thumb is. The price: notes about a stop are only in `/trip show`.

## What changed, file by file
- `services/on_discord.py`: `/today`, `/spent`, `/find`, and a message that only says a cost. They ask the same code as the iPhone page. No model is asked.
- `services/spending.py`: money by its name: yen, euros, pounds, pesos and more. In a country whose money has that name, that one is meant.
- `bot.py`, `run.py`: hand the traveler's own phone side to the bot; the help names the new commands.
- The commands answer in NineS's own channel or in a private message, and only the owner. Nothing of this can appear in a shared channel. `/find` answers so that only the one who asked can read it, since a booking code can be in it.

## Checked
- With stand-ins for Discord: the card, "been there", costs with and without a trip, what is no cost ("spent 3 days on the coast"), a stranger, and a start before the engine is ready. Discord's own limits for names and texts.
- 30 new tests.
- Not tried: the commands on the real Discord. They appear there with the first start of this version.
- 1083 passed.

## Iteration log entry
- Goal: the day and the money where the traveler already is.
- Look upgrade: compact cards with one marked next step and a bar for the budget.
- Ease-of-use upgrade: a cost in one plain sentence.
- Tests: 1083 passed.
