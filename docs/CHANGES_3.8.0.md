## In short
What NineS says by itself used to exist only on Discord. The desktop program now keeps and shows it.

## What changed, file by file
- `services/notices.py` (new): the last 60 messages in `data/notices.json`, new until seen. `bot.announce`, the arrival briefing and the "Discord is off" path in `run.py` add to it. Off in tests and dry runs.
- `services/desk.py`: actions `notices` and `notices_seen`; `overview` carries the count. `desktop/saved.py` reads them while NineS is off.
- `desktop/qml/pages/Notices.qml` (new), `Main.qml`: the bell, the panel (Ctrl+N), the icon near the clock and the Windows notification (Qt.labs.platform, part of Qt).
- `desktop/richtext.py`: a card's short text starts with a capital when its bold label is left out.

## Checked
- In the window: dark, light and small; opening, unfolding, Escape, marked as seen.
- On Windows for real: the icon appears, a message arriving while the window is minimized is announced, the program closes cleanly.
- 820 passed.

## Iteration log entry
- Message center in the desktop program, Windows notifications, an icon near the clock.
- Tests: 820 passed.
