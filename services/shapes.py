"""3.0.0: the saved travel data in the shape the desktop draws it. Standard library only, because both sides use
it: the running NineS (services/desk.py) and the desktop program when NineS is not running (desktop/saved.py)."""
from __future__ import annotations

import math
import re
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
        text = re.sub(r"^PRIMARY_LOCAL_PHRASE:.*\n+", "", text.lstrip())
    return {"role": role, "text": text, "at": at}
