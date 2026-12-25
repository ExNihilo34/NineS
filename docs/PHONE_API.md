# What a phone can ask of NineS

This is the whole interface a phone app has: the iPhone page at `/app` uses nothing else, and neither should any other app.
What is here stays: things may be added (5.7.0 added places around and kept places), none is taken away or renamed
(`tests/unit/test_phone_contract.py` holds it to that).

## Address and sign-in

- NineS runs on the traveler's own computer and is reached over HTTPS at an address only they have.
- `/tracker` in Discord shows the private link, `https://<address>/app?token=<private>&user_id=<number>`. The same link is a
  picture to scan in the desktop program, under NineS. **The token is the key to everything below.** An app asks for
  this link once (paste or scan), takes the address, `token` and `user_id` out of it and keeps them in the Keychain.
  Never put an address, a token or a user number in source code, a log, a screenshot or a repository.
- Every request carries the token in the header `X-NineS-Token`, never in the address. `?user_id=<number>` may be added; without it the traveler NineS
  belongs to is meant.
- The address and the token stay the same when NineS restarts or is updated. There are no accounts, no sessions, no expiry and nothing to refresh. The link only changes when the traveler renews it. **401** or **403**: the link is wrong or was renewed, ask for it again.

## Reading

### `GET /api/app/summary`
Everything for the first screen and the trips. Ask when the app opens and after something was sent. Keep the last answer and show it without a signal.

```json
{
  "version": "5.4.0",
  "here": {"place": "Alfama, Lisbon", "country": "Portugal", "minutes_ago": 14},
  "facts": {"weather": "49.3°F · 9.6°C", "sky": "Clear sky", "rate": "$1 = 0.93 EUR", "sos": "112 (police, ambulance and fire)"},
  "today": {
    "id": "lisbon-dec-2026", "trip": "Lisbon, Portugal", "date": "2026-12-25", "label": "Fri Dec 25", "title": "Hills and tiles", "next": 1,
    "places": [{"n": 1, "name": "Miradouro da Graça", "when": "Morning", "been": false, "go": "https://www.google.com/maps/dir/?api=1&..."}],
    "booked": [{"kind": "table", "name": "Dinner with fado", "at": "8:30 PM", "until": "", "place": "Rua dos Remédios", "now": "begin"}]
  },
  "costs": {
    "trip": "Lisbon, Portugal", "currency": "EUR", "today": 38.83, "each": 205.96, "total": 320.95, "budget": 900.0,
    "latest": [{"what": "Breakfast", "amount": 6.4, "currency": "EUR", "usd": 7.44}]
  },
  "trips": [{"title": "Lisbon, Portugal", "dates": "Thu Dec 24 – Sun Dec 27, 2026", "countdown": "starts today", "state": "now", "focus": true, "notes": 0, "places": 11, "planned": true}],
  "kept": [{"id": "0f3c", "name": "Museu Nacional do Azulejo", "kind": "Museum", "note": "Closed on Mondays.", "been": false, "lat": 38.7249, "lon": -9.1139, "go": "https://www.google.com/maps/dir/?api=1&..."}]
}
```

- `here`, `today`, `costs` can be `null`; `facts` and any field in it can be missing. **A server older than 5.3.0 sends only `here` and `trips`.** Read every field as optional.
- `today` is there only on a day with a plan or a booking. `next` is the `n` of the first stop not seen, or `null`.
- `booked[].now` is `begin`, `stay` or `leave`. `kind` is one of `flight`, `train`, `bus`, `ferry`, `car`, `stay`, `table`, `ticket`, `other`; treat an unknown one as `other`.
- `today`, `each`, `total`, `budget` in `costs` are US dollars. `each` is what one day may cost, `null` without a budget and dates. `usd` is `null` when no rate was known.
- `state` of a trip is `now`, `upcoming`, `past` or `undated`.
- `kept` (5.7.0) is the list of places the traveler wants to remember, the newest first, up to 100. They have a spot on the map, so a phone can sort them by distance and works without a signal.
  A server without it is older than 5.7.0: hide the search around as well.
- Where the traveler is comes as a name, never as coordinates. Booking codes and booking notes are never sent. That is on purpose.

### `GET /api/app/phrases`
The whole phrasebook, for reading without a signal.

```json
{
  "essentials": 12,
  "places": [{"country": "Portugal", "code": "PT", "why": "where you are"}],
  "phrases": [{"id": "6e0eb191072d", "said": "The check, please", "local": "A conta, por favor", "sound": "uh KOHN-tuh, poor fuh-VOR", "tip": "It only comes when you ask.",
               "code": "PT", "country": "Portugal", "language": "Portuguese", "lang": "pt"}]
}
```
`lang` is for the phone's own voice. **404** on a server older than 5.4.0: hide the phrasebook.

### `GET /health`
With the token: `{"ok": true, "status": "ok", "checkup": {"level": "ok", "footer": "...", "lines": [{"level": "ok", "label": "...", "text": "..."}]}, "week": ["..."]}`.
`level` is `ok`, `watch` or `problem`. Without the token only `{"ok": true}`, so **an answer without `status` means the link is wrong.**

## Writing

`POST` with a JSON body. The token must be in the header `X-NineS-Token` here; no other place counts.

| Address | Body |
| --- | --- |
| `/api/app/cost` | `{"key", "at", "text": "12.50 lunch"}`. Without a currency it is the trip's own; `$20` and `20 USD` are dollars. |
| `/api/app/note` | `{"key", "at", "text": "...", "rating": 0}`. `rating` is 0 for none, or 1 to 5. |
| `/api/app/been` | `{"key", "at", "trip": today.id, "date": today.date, "name": places[].name, "been": true}` |
| `/api/app/say` | `{"code": "PT", "country": "Portugal", "text": "Is this seat free?"}`, or `"essentials": true` in place of `text`. Takes up to two minutes; one at a time. Answers `{"id", "added"}` and the whole phrasebook as above. |

| `/api/app/keep` (5.7.0) | `{"key", "at", "place": {"name", "kind", "address", "lat", "lon"}}` keeps a place, as it came from a search. `{"key", "at", "keep": false, "id": "0f3c"}` takes it off the list. |

- `key`: 8 to 40 random characters, made once for each item. `at`: seconds since 1970, when it was written.
- **Write it down on the phone first, then send.** Sending the same `key` again is safe: it is written once and answered with `"again": true`. An item may wait up to 30 days; NineS
  files it on the day and at the place where it was written. A newer `been` for the same stop replaces the one that waits.
- A cost, note or tick is answered with `{"ok": true, "again": false, "said": "Lunch: 12.50 EUR ($14.53), Lisbon, Portugal"}`. `said` can be shown as it is.

| Answer | What to do |
| --- | --- |
| 422 | NineS could not use it. `detail` says why, in words for the traveler. Keep the item, offer to change it, do not send it again by itself. |
| 413 | Longer than 24,000 bytes. As with 422. |
| 429 | More than 60 in a minute. Keep it and try again in a minute. |
| 5xx, or no answer | Keep it and try again later, with the same `key`. |

## Places around (5.7.0)

`POST /api/app/near` with the token in the header and `{"what": "cafe", "lat": 38.7118, "lon": -9.13, "open_now": false}`. It writes nothing down and needs no `key`.

```json
{
  "what": "Cafe",
  "places": [{"id": "9b1e", "name": "Quiosque Portas do Sol", "kind": "Cafe", "miles": 0.04, "walk": 1, "open": false, "hours": "Opens at 9 AM", "address": "Largo das Portas do Sol",
              "lat": 38.7121, "lon": -9.1301, "go": "https://www.google.com/maps/dir/?api=1&...", "kept": false}]
}
```

- `what` is any word: `ramen`, `a playground`. These always work: `restaurant`, `cafe`, `restroom`, `pharmacy`, `atm`, `supermarket`, `hospital`, `transit`, `bakery`, `viewpoint`.
- `lat` and `lon` are where the phone is. Without them NineS uses the last place it heard. The spot is used for this search and not kept as the traveler's location.
- `open` is `null` when nobody knows; `hours` is then empty or the hours as written on the map. The closest come first, up to ten.
- It can take 20 seconds, the free map services are slow at times. **422** with "The map services are busy right now" means: offer to try again.

## What a phone cannot do

Asking NineS a question, changing a trip or reading the journal are not offered to phones. They need the desktop's own link,
which is never reachable from outside the computer. In a native app, leave them out rather than show a button that cannot work.

## Where the phone is

`POST /api/location`, with the token in the header:
`{"user_id": <number>, "lat": 38.71, "lon": -9.13, "accuracy": 12.0, "tst": 1798172400, "device": "NineS app", "force_briefing": false}`

- `tst` (seconds since 1970) is when the phone was there; a point up to 7 days old keeps its time. `accuracy` is in meters.
- `device`: letters, digits, spaces, `-` and `_`, up to 40. Keep it the same for one phone.
- `force_briefing: true` asks for a briefing in Discord right away. Send it only when the traveler pressed a button for it.
- Answers `{"status": "ok", "neighborhood", "city", "country", "in_transit", "weather": {"temp_f", "temp_c", "condition"} or null, "currency_rate_str", "emergency_number", "briefing_sent", ...}`.
- Do not send more often than every 15 seconds. When another app already sends this phone's way (OwnTracks does), a second one that sends all the time
  only repeats it: send when the traveler asks to check in.
