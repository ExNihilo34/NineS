## In short
Two small untruths found on the live screens during the final review.

## What changed, file by file
- `services/storage.py`, `services/desk.py`: `has_phone_points` and `phone_known`: a phone that ever sent a place counts as connected. Before, only today's signals counted.
- `desktop/qml/pages/Welcome.qml`: the first steps leave once a place and a phone are known; they stayed for anyone without a planned trip.
- `services/phone_photos.py`: a refused or unreachable photo library is remembered for the health page whoever asked for the photos.
- `bot.py`: before the first look at the photos the health page no longer says that they work.
- `tests/unit/test_v3152_first_steps.py` (new).

## Checked
- 860 passed.

## Iteration log entry
- First steps know a phone that was quiet today; the health page knows about refused photos.
- Tests: 860 passed.
