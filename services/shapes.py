"""3.0.0: the saved travel data in the shape the desktop draws it. Standard library only, because both sides use
it: the running NineS (services/desk.py) and the desktop program when NineS is not running (desktop/saved.py)."""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta
from typing import Any, Optional

MAX_TRAIL_POINTS = 4000
TRAIL_GAP_S = 6 * 3600                 # a longer silence starts a new line on the map
UNKNOWN = {"", "Unknown area", "Unknown City", "Unknown Country"}


def known(value: Any) -> str:
    text = str(value or "").strip()
    return "" if text in UNKNOWN else text


def meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    a, b = math.radians(lat1), math.radians(lat2)
    h = (math.sin((b - a) / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * 6371000.0 * math.atan2(math.sqrt(h), math.sqrt(max(0.0, 1 - h)))


def place_label(neighborhood: Any, city: Any, country: Any = "") -> str:
    hood, town = known(neighborhood), known(city)
    parts = [hood] if hood else []
    if town and town != hood:
        parts.append(town)
    return ", ".join(parts) or known(country) or "Unnamed place"


FLIGHT_MPH, FLIGHT_MILES = 160.0, 60.0
IMPOSSIBLE_MPH = 900.0


def _mph(a: dict, b: dict) -> float:
    miles = meters(a["latitude"], a["longitude"], b["latitude"], b["longitude"]) / 1609.344
    return miles / (max(60.0, b["recorded_at"] - a["recorded_at"]) / 3600) if miles > 3 else 0.0


def without_jumps(points: list[dict]) -> list[dict]:
    """The points without impossible ones: a phone that is an ocean away for a moment was not there. (Phones guess
    their place from Wi-Fi names now and then.) A spot goes only when leaving it out makes the way possible, and only
    when it lasted under two hours; anything else stays as it was recorded."""
    out: list[dict] = []
    skip_until = -1
    for i, p in enumerate(points):
        if i < skip_until:
            continue
        if out and _mph(out[-1], p) > IMPOSSIBLE_MPH:
            # Is the new spot the false one? Then the trail soon goes on from where it was.
            k = i + 1
            while k < len(points) and points[k]["recorded_at"] - p["recorded_at"] < 7200 and _mph(out[-1], points[k]) > IMPOSSIBLE_MPH:
                k += 1
            if k < len(points) and points[k]["recorded_at"] - p["recorded_at"] < 7200:
                skip_until = k
                continue
            # Or was the spot before it false? Then the way from the one before that is possible.
            b = len(out) - 1
            while b >= 0 and out[-1]["recorded_at"] - out[b]["recorded_at"] < 7200 and _mph(out[b], p) > IMPOSSIBLE_MPH:
                b -= 1
            if b >= 0 and out[-1]["recorded_at"] - out[b + 1]["recorded_at"] < 7200 and _mph(out[b], p) <= IMPOSSIBLE_MPH:
                del out[b + 1:]
        out.append(p)
    return out


def clock_there(ts: float, lon: float) -> datetime:
    """The time of day where the point was: this computer's clock near home, else the hour its longitude says."""
    here = datetime.fromtimestamp(ts)
    home = datetime.fromtimestamp(ts).astimezone().utcoffset() or timedelta()
    there = timedelta(hours=round(lon / 15))
    return here if abs(there - home) <= timedelta(hours=1.5) else here - home + there


def day_span(day: str, zone: str) -> tuple[float, float]:
    """The first and last second of a day ("2026-12-24") on the clock of a place; without a known zone, on this computer's."""
    from zoneinfo import ZoneInfo
    try:
        there = ZoneInfo(zone) if zone else None
    except (KeyError, ValueError, OSError):
        there = None
    first = datetime.strptime(day, "%Y-%m-%d")
    return first.replace(tzinfo=there).timestamp(), (first + timedelta(days=1)).replace(tzinfo=there).timestamp()


def thin_trail(points: list[dict], min_m: float = 25.0, limit: int = MAX_TRAIL_POINTS) -> list[list[list[float]]]:
    """GPS points as lines for the map: [[lat, lon, time], ...] per stretch. Points almost on top of the last
    kept one are dropped, and a long silence starts a new line, so a flight is not drawn as a street."""
    lines: list[list[list[float]]] = []
    last: Optional[dict] = None
    last_time = 0.0
    for p in points:
        lat, lon, ts = float(p["latitude"]), float(p["longitude"]), float(p["recorded_at"])
        if lat == 0.0 and lon == 0.0:
            continue
        if last is None or ts - last_time > TRAIL_GAP_S:
            lines.append([[round(lat, 5), round(lon, 5), round(ts)]])
            last = p
        elif meters(float(last["latitude"]), float(last["longitude"]), lat, lon) >= min_m:
            lines[-1].append([round(lat, 5), round(lon, 5), round(ts)])
            last = p
        last_time = ts
    total = sum(len(x) for x in lines)
    if total > limit and min_m < 3000:
        return thin_trail(points, min_m * 2, limit)
    return lines


def trail_miles(lines: list[list[list[float]]]) -> float:
    total = 0.0
    for line in lines:
        for a, b in zip(line, line[1:]):
            total += meters(a[0], a[1], b[0], b[1])
    return round(total / 1609.344, 1)


def stop_dict(s: Any) -> dict:
    return {"id": s.id, "place": place_label(s.neighborhood, s.city, s.country), "city": known(s.city),
            "country": known(s.country), "address": s.formatted_address or "", "lat": s.latitude,
            "lon": s.longitude, "arrived": s.arrived_at, "left": s.last_seen_at,
            "minutes": round(max(s.duration_minutes or 0.0, (s.last_seen_at - s.arrived_at) / 60))}


def entry_dict(e: Any) -> dict:
    return {"id": e.id, "type": e.entry_type, "title": e.title or "", "body": e.body or "",
            "place": place_label(e.neighborhood, e.city, e.country), "city": known(e.city),
            "country": known(e.country), "lat": e.latitude or 0.0, "lon": e.longitude or 0.0,
            "weather": e.weather_summary or "", "rating": e.rating or 0, "at": e.created_at}


def visited(stops: list[Any]) -> list[dict]:
    """The places the phone has stayed at, by city: how often, how long, when last."""
    by: dict[tuple[str, str], dict] = {}
    for s in stops:
        city, country = known(s.city), known(s.country)
        if not (city or country):
            continue
        row = by.setdefault((city, country), {"city": city or country, "country": country, "stops": 0, "minutes": 0,
                                              "lat": s.latitude, "lon": s.longitude, "first": s.arrived_at,
                                              "last": s.last_seen_at, "code": s.country_code or ""})
        row["stops"] += 1
        row["minutes"] += round(max(0.0, (s.last_seen_at - s.arrived_at) / 60))
        row["first"], row["last"] = min(row["first"], s.arrived_at), max(row["last"], s.last_seen_at)
    return sorted(by.values(), key=lambda r: -r["last"])


def lookback(points: list[dict], stops: list[Any], notes: int, days: int, now: float) -> dict:
    """Where the time went: miles on the ground per day and per hour, miles flown, the addresses with the most time,
    and a few records. All of it is counted from saved points and stops, on the clock of the place."""
    clean = without_jumps(points)
    lines = thin_trail(clean, limit=10 ** 9)
    # Flights get their own number: one of them would dwarf every walk. The phone is off for hours up there, so they
    # are counted between saved points, not along the drawn trail (which breaks at long gaps).
    hops = [(meters(a["latitude"], a["longitude"], b["latitude"], b["longitude"]) / 1609.344, _mph(a, b)) for a, b in zip(clean, clean[1:])]
    flown = sum(miles for miles, mph in hops if miles > FLIGHT_MILES and mph > FLIGHT_MPH)
    per_day: dict[str, float] = {}
    per_hour = [0.0] * 24
    for line in lines:
        for a, b in zip(line, line[1:]):
            miles, at = meters(a[0], a[1], b[0], b[1]) / 1609.344, clock_there(b[2], b[1])
            if miles > FLIGHT_MILES and miles / max(1e-6, (b[2] - a[2]) / 3600) > FLIGHT_MPH:
                continue
            per_day[f"{at:%Y-%m-%d}"] = per_day.get(f"{at:%Y-%m-%d}", 0.0) + miles
            per_hour[at.hour] += miles
    seen = {f"{clock_there(p['recorded_at'], p['longitude']):%Y-%m-%d}" for p in points}
    by: dict[str, dict] = {}
    for s in stops:
        row = stop_dict(s)
        name = row["address"].split(",")[0] or row["place"]
        spot = by.setdefault(f"{name}|{row['city']}", {"name": name, "place": row["place"], "minutes": 0, "visits": 0,
                                                       "lat": row["lat"], "lon": row["lon"], "id": row["id"], "last": 0})
        spot["minutes"] += row["minutes"]
        spot["visits"] += 1
        if row["left"] > spot["last"]:
            spot["last"], spot["id"] = row["left"], row["id"]
    top = sorted(by.values(), key=lambda r: -r["minutes"])
    far = None
    if len(top) > 1:
        base = top[0]
        spot = max(top[1:], key=lambda r: meters(base["lat"], base["lon"], r["lat"], r["lon"]))
        far = {**spot, "miles": round(meters(base["lat"], base["lon"], spot["lat"], spot["lon"]) / 1609.344, 1), "from": base["name"]}
    best = max(per_day.items(), key=lambda kv: kv[1], default=None)
    today = datetime.fromtimestamp(now).date()
    first = min(seen, default="")
    # A place ahead of this computer's clock can already be in tomorrow, so there can be a day more than counted here.
    span = max(len(seen), min(days, (today - datetime.fromisoformat(first).date()).days + 1)) if first else 0
    calendar = [f"{today - timedelta(days=i):%Y-%m-%d}" for i in range(min(371, days) - 1, -1, -1)]
    return {"days": days, "first": first, "span": span, "tracked": len(seen), "miles": round(sum(per_day.values()), 1),
            "flown": round(flown),
            "stops": len(stops), "notes": notes, "cities": len({(r["city"], r["country"]) for r in visited(stops)}),
            "countries": len({r["country"] for r in visited(stops) if r["country"]}),
            "calendar": [{"d": d, "miles": round(per_day.get(d, 0.0), 1), "seen": d in seen} for d in calendar],
            "hours": [round(x, 1) for x in per_hour], "top": top[:6],
            "best": {"d": best[0], "miles": round(best[1], 1)} if best and best[1] >= 0.1 else None, "far": far}


_PART = re.compile(r"^\s*(?P<dash>[-•]\s+)?(?:#{2,5}\s*)?\*{0,2}\s*(?:[^\w*#>|-]+\s*)?((?:early |late )?(?:morning|midday|noon|lunch|afternoon|evening|night|dinner))"
                   r"\b([^*\n:]{0,60})[:\s]*\*{0,2}[:\s]*(.*)$", re.I)
_PIN = re.compile(r"\[([^\]\n]{1,120})\]\(<?https://www\.google\.com/maps/search/[^)>\s]*?(-?\d{1,2}\.\d{3,})(?:%2C|,)(-?\d{1,3}\.\d{3,})[^)>\s]*>?\)")
# "**Dom José I** (statue) · [🧭](...destination=38.70,-9.13...)": the name in bold, only the directions linked.
_BOLD_PIN = re.compile(r"\*\*([^*\[\]\n]{2,120})\*\*[^\n\[]{0,160}\[🧭\]\(<?https://www\.google\.com/maps/dir/[^)>\s]*?destination="
                       r"(-?\d{1,2}\.\d{3,})(?:%2C|,)(-?\d{1,3}\.\d{3,})[^)>\s]*>?\)")
_KINDS = (("early", "morning"), ("morning", "morning"), ("midday", "noon"), ("noon", "noon"), ("lunch", "noon"),
          ("dinner", "evening"), ("evening", "evening"), ("night", "night"))


def part_head(line: str) -> Optional[tuple[str, str, str]]:
    """(its words, its kind, what follows on the line) when a line opens a time of day, else None.
    "**Morning**" or "**Morning:** walk to..." does; "Morning trains are full" does not. So does "- **Morning:** walk to...",
    but "- **Morning tip:** ..." is a tip."""
    m = _PART.match(line)
    if m and m["dash"] and (m.group(3).strip() or "**" not in line[:6]):
        m = None
    if not m or not ("**" in line[:6] or line.lstrip().startswith("#") or not (m.group(3) + m.group(4)).strip()):
        return None
    word = m.group(2)
    when = f"{word}{m.group(3).rstrip(' .,-—–')}".strip()
    return when[0].upper() + when[1:], "afternoon" if "afternoon" in word.lower() else next((k for w, k in _KINDS if w in word.lower()), ""), m.group(4)


def plan_parts(text: str) -> dict:
    """One day of a trip plan as a timeline: its headline, its parts (morning, afternoon, evening, ...) and the
    places in it with their spots on the map, numbered in the order they come up. A day that is written another way
    comes back as one part, so nothing is ever lost."""
    lines = (text or "").strip().splitlines()
    head = re.sub(r"[#*]+", "", lines[0]).strip() if lines else ""
    title = re.split(r"\s+[—–-]\s+|:\s+", head, maxsplit=1)
    parts: list[dict] = [{"when": "", "kind": "", "lines": []}]
    for line in lines[1:]:
        if line.strip() in ("---", "***", "___"):
            continue
        head_ = part_head(line)
        if head_ is not None:
            parts.append({"when": head_[0], "kind": head_[1], "lines": [head_[2]] if head_[2] else []})
        else:
            parts[-1]["lines"].append(line)
    out, places, seen = [], [], {}
    for part in parts:
        body = "\n".join(part["lines"]).strip()
        if not body and not part["when"]:
            continue
        numbers = []
        for m in sorted((*_PIN.finditer(body), *_BOLD_PIN.finditer(body)), key=lambda m: m.start()):
            name, lat, lon = m.group(1).strip(), m.group(2), m.group(3)
            if name not in seen:
                seen[name] = len(places) + 1
                places.append({"n": seen[name], "name": name, "lat": float(lat), "lon": float(lon)})
            if seen[name] not in numbers:
                numbers.append(seen[name])
        out.append({"when": part["when"], "kind": part["kind"], "text": body, "stops": numbers})
    return {"title": title[1].strip() if len(title) > 1 else "", "parts": out, "places": places}


_SHORT_LINK = re.compile(r"\[([^\]\n]+)\]\([PD]\d+\)")
_COMPASS = re.compile(r"(?:[ \t]*·)?[ \t]*(?:\[🧭\]\([^)\n]*\)|🧭[ \t]*\[[^\]\n]*\]\([PD]\d+\)|\[[^\]\n]*\]\(D\d+\))")
_HALF_LINK = re.compile(r"\[[^\]\n]*$|\[[^\]\n]*\]\(?[^)\n]*$")


def draft_text(text: str) -> str:
    """An answer that is still being written, fit to look at: the place links get their addresses only at the end,
    so until then the names stand alone, and a link that is only half there waits."""
    text = _HALF_LINK.sub("", without_ids(text)).rstrip()
    return re.sub(r"(?:^|\s)[*_#>\-🧭·\s]+$", "", text)


def without_ids(text: str) -> str:
    """Leaves out the short place IDs the writer uses inside NineS ("[Cafe](P1)"), keeping the names."""
    return _SHORT_LINK.sub(lambda m: m.group(1), _COMPASS.sub("", text or ""))


# NineS writes some requests itself (/phrase, /nearby, /prep) and they are remembered like chat. On screen they read as
# what the traveler wanted, without the instructions meant for the model.
_OWN = ((re.compile(r"^Give the user the exact local phrases needed for: \*\*(.+?)\*\*", re.S), "How do I say: {}"),
        (re.compile(r"^The user is looking for \*\*(.+?)\*\* in or near \*\*(.+?)\*\*", re.S), "{} in {}"),
        (re.compile(r"^The user is looking for \*\*(.+?)\*\* near their current", re.S), "{} near me"),
        (re.compile(r"^Create an actionable \*\*Pre-Trip Preparation Briefing\*\* for an American citizen traveling to \*\*(.+?)\*\*", re.S),
         "Get me ready for {}"))


def turn_dict(role: str, text: str, at: float) -> dict:
    text = text or ""
    if role == "user":
        for pattern, words in _OWN:
            match = pattern.match(text)
            if match:
                text = words.format(*match.groups())
                text = text[:1].upper() + text[1:]
                break
    else:
        text = without_ids(re.sub(r"^PRIMARY_LOCAL_PHRASE:.*\n+", "", text.lstrip()))
    return {"role": role, "text": text, "at": at}


def sun_times(lat: float, lon: float, now: float) -> dict:
    """Sunrise and sunset (seconds since 1970) of the day around `now` at a place, from the sunrise equation; good to
    a couple of minutes. {"rise": None, "set": None, "up": ...} where the sun stays up or down all day."""
    days = now / 86400 + 2440587.5 - 2451545.0
    star = round(days + lon / 360) - lon / 360                      # the solar noon nearest to `now`
    m = math.radians((357.5291 + 0.98560028 * star) % 360)
    center = 1.9148 * math.sin(m) + 0.02 * math.sin(2 * m) + 0.0003 * math.sin(3 * m)
    long = math.radians((math.degrees(m) + center + 180 + 102.9372) % 360)
    noon = star + 0.0053 * math.sin(m) - 0.0069 * math.sin(2 * long)
    tilt = math.asin(math.sin(long) * math.sin(math.radians(23.4397)))
    phi = math.radians(max(-89.9, min(89.9, lat)))
    angle = (math.sin(math.radians(-0.833)) - math.sin(phi) * math.sin(tilt)) / (math.cos(phi) * math.cos(tilt))
    if abs(angle) >= 1:
        return {"rise": None, "set": None, "up": angle < 0}
    half = math.degrees(math.acos(angle)) / 360
    first, last = ((noon + x + 2451545.0 - 2440587.5) * 86400 for x in (-half, half))
    return {"rise": round(first), "set": round(last), "up": first <= now <= last}
