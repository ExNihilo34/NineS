## In short
An answer takes 5 to 60 seconds to write. Now it can be read from the first words on, and stopped.

## What changed, file by file
- `services/llm.py`: `live_text`, a private channel for "the text so far". Without a reader nothing changes (Discord, phone, background work).
- `services/oracle.py`: `stream` / `_streamed` read the answer in pieces; hidden thinking is never shown; when Oracle drops out, the draft is cleared and the other model starts over. `services/memory.py`: NineS's own notes are never shown.
- `services/desk.py`: `draft` (read along) and `stop`. `desktop/qml/NineS/Api.qml`, `Thinking.qml` and the pages use them.
- `services/trip.py`: `drop_unknown_ids`. A place code the writer made up keeps the name and loses the link; before, it stayed in the text or led to an empty map.
- `services/shapes.py`: half-finished links and marks wait until they are complete.

## Checked
- By hand on the test copy: a chat answer and a briefing while they were written, and Stop in the middle.
- 790 passed.

## Iteration log entry
- Answers appear while they are written; Stop ends the work; made-up place codes removed.
- Tests: 790 passed.
