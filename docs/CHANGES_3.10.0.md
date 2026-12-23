## In short
Every screen can be used with the keyboard alone, and the Money tool shows where a rate comes from.

## What changed, file by file
- `services/weather_currency.py` (`get_rate_history`), `services/desk.py` (`rates`), `desktop/qml/NineS/Spark.qml` (new), `Toolkit.qml`: three months of the European Central Bank's daily rates through frankfurter.dev, already used as a spare source. About 30 currencies; for others the card stays away.
- `desktop/qml/NineS/Area.qml`: Tab leaves a text box. `Scroll.qml`, `Journal.qml`: the page follows the keyboard. `Main.qml`: after a change of page the keyboard starts from the page list instead of nowhere.
- `Theme.qml`: green, amber and red in the light look reach the 4.5 to 1 contrast of the accessibility guidelines (WCAG 2.2, 1.4.3).
- `tools/desk_access.py` (new): walks through every page with Tab and checks names, order, visibility and contrast.
- `services/checkup.py`, `run.py`: a NineS without a Discord bot is no longer reported as broken, since its own window does everything.

## Checked
- `tools/desk_access.py`: 268 stops on nine pages, all named; before this version Tab ended in the chat box.
- In the window: rates for EUR, THB and swapped to USD.
- 828 passed.

## Iteration log entry
- Exchange rate over three months, full keyboard use, better contrast in the light look, Discord optional in the check-up.
- Tests: 828 passed.
