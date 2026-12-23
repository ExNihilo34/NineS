## In short
The emergency screen listed an assisted-living home and a massage shop, because they were nearest. Now it puts first what helps someone who is hurt. The journal has a page for the phone's pictures.

## What changed, file by file
- `services/emergency.py` (new): police, ambulance and fire for 159 countries and territories, built from Wikipedia's list and Microsoft's list for phone systems, only where both name the same numbers. All twelve numbers NineS already had agree with it. Colombia and others where the lists differ are left out.
- `services/desk.py` (`in_need`), `services/categories.py`: "hospital" no longer means clinic; hospitals are looked for within 10 miles, those known to take emergencies first.
- `services/location.py`: the free map was asked for 30 places, and it gives them by age, not distance. It is now asked for 400, then sorted.
- `services/phone_photos.py` (`page`, `thumbs`), `desktop/qml/pages/Photos.qml` (new): mosaics by moment, a viewer with arrow keys. Pictures come from the owner's Mac, stay in memory and go nowhere else. Naming places for hundreds of photos takes seconds, not minutes.
- When macOS refuses the photo library, NineS now says which switch to turn on, and what that switch opens.

## Checked
- The photo page with invented pictures. The real library is still closed to NineS by macOS, so that part has not been seen working.
- 810 passed.

## Iteration log entry
- Emergency numbers from two agreeing lists, real hospitals first, photo page, nearest places no longer missed on the free map.
- Tests: 810 passed.
