"""The day you are on (4.5.0): which stops of a trip's plan are for today, which are behind you, and the plan as a calendar
file. Standard library only, so the window can use it while NineS is off."""
from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Optional
from zoneinfo import ZoneInfo

from services import bookings

NEAR_MILES = 0.1         # a stay this close to a planned place counts as having been there


def local_date(zone: str = "", now: Optional[float] = None) -> date:
    """Today's date at the place itself: past midnight in Tokyo is already the next day of the plan."""
    try:
        there = ZoneInfo(zone) if zone else None
    except Exception:                                      # an unknown zone name, or no zone data on this PC
        there = None
    at = datetime.now(timezone.utc) if now is None else datetime.fromtimestamp(now, timezone.utc)
    return at.astimezone(there).date()


def miles(a_lat: float, a_lon: float, b_lat: float, b_lon: float) -> float:
    r = math.pi / 180
    h = (math.sin((b_lat - a_lat) * r / 2) ** 2
         + math.cos(a_lat * r) * math.cos(b_lat * r) * math.sin((b_lon - a_lon) * r / 2) ** 2)
    return 7917.5 * math.asin(math.sqrt(min(1.0, h)))


def key(day: date, name: str) -> str:
    return f"{day.isoformat()}|{name}"


def clean(been: Any) -> dict[str, bool]:
    """What was ticked by hand: "2027-01-14|Belém Tower" -> yes or no."""
    return {k: v for k, v in been.items() if isinstance(k, str) and isinstance(v, bool)} if isinstance(been, dict) else {}


def plan_of(day: date, days: Iterable[dict], been: Any, stops: Iterable[Any], booked: Iterable[dict] = ()) -> Optional[dict]:
    """The section of the plan for `day`, each place with "been": ticked by hand, or else seen in today's stops.
    `next` is the number of the first place still ahead (0 when all are done). None when the plan has no such day
    and nothing is booked for it."""
    label = f"{day:%a %b} {day.day}"
    found = next((d for d in days if d.get("date") == day.isoformat() or (not d.get("date") and d.get("label") == label)), None)
    if found is None or not found.get("parts"):
        found = {"parts": []}
    mine = bookings.on(list(booked), day.isoformat())
    if not found["parts"] and not mine:
        return None
    hand = clean(been)
    at = [(s.latitude, s.longitude) for s in stops]
    places = []
    for p in found.get("places") or []:
        seen = any(miles(p["lat"], p["lon"], lat, lon) <= NEAR_MILES for lat, lon in at)
        places.append({**p, "been": hand.get(key(day, p["name"]), seen)})
    whens = {n: part["when"] for part in reversed(found["parts"]) for n in part["stops"]}
    for p in places:
        p["when"] = whens.get(p["n"], "")
    return {"date": day.isoformat(), "label": label, "title": found.get("title") or "", "parts": found["parts"], "places": places, "booked": mine,
            "next": next((p["n"] for p in places if not p["been"]), 0)}


# - the calendar file -
_LINK = re.compile(r"\[([^\]\n]+)\]\(<?[^)\s>]*>?\)")


def _plain(text: str) -> str:
    text = re.sub(r"[*_#`]+", "", _LINK.sub(r"\1", text)).replace("🧭", "")
    return re.sub(r"[ \t]+(·[ \t]*)?$", "", text, flags=re.M).strip()


def _line(name: str, value: str) -> str:
    """One property, escaped, and folded the way calendar files want it: at most 75 bytes, never inside a letter."""
    value = value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")
    rows, row = [], ""
    for ch in f"{name}:{value}":
        if len((row + ch).encode("utf-8")) > 74:
            rows.append(row)
            row = " "
        row += ch
    return "\r\n".join([*rows, row])


def _booked(uid: str, stamp: str, b: dict) -> list[str]:
    """A booking with its real times, in the clock of the place (no time zone, so 2:20 PM stays 2:20 PM there)."""
    first, last = date.fromisoformat(b["date"]), date.fromisoformat(b["end_date"] or b["date"])
    if b["time"] and b["kind"] not in ("stay", "car"):
        start = datetime.fromisoformat(f"{b['date']}T{b['time']}")
        end = datetime.fromisoformat(f"{last.isoformat()}T{b['end_time']}") if b["end_time"] else start
        if end <= start:                                   # not written, or a flight that lands "before" it took off
            end = start + timedelta(hours=1)
        when = [f"DTSTART:{start:%Y%m%dT%H%M%S}", f"DTEND:{end:%Y%m%dT%H%M%S}"]
    else:
        when = [f"DTSTART;VALUE=DATE:{first:%Y%m%d}", f"DTEND;VALUE=DATE:{max(last, first + timedelta(days=1)):%Y%m%d}"]
    about = "\n".join(x for x in (f"Booking code: {b['code']}" if b["code"] else "", b["note"]) if x)
    return ["BEGIN:VEVENT", _line("UID", f"{uid}@nines"), f"DTSTAMP:{stamp}", *when, _line("SUMMARY", b["title"]),
            *([_line("DESCRIPTION", about)] if about else []), *([_line("LOCATION", b["place"])] if b["place"] else []), "END:VEVENT"]


def calendar_file(trip: Any, title: str, days: list[dict], now: Optional[datetime] = None) -> str:
    """The trip as an .ics file: one entry across its days, one for each planned day and one for each booking.
    The days are all-day entries: the plan says morning and evening, so exact hours would be made up. Loading it again updates the same entries."""
    first = date.fromisoformat(trip.start)
    last = date.fromisoformat(trip.end) if trip.end else first
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")

    def event(uid: str, start: date, end: date, name: str, about: str = "", where: str = "") -> list[str]:
        rows = ["BEGIN:VEVENT", _line("UID", f"{uid}@nines"), f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{start:%Y%m%d}",
                f"DTEND;VALUE=DATE:{end + timedelta(days=1):%Y%m%d}", _line("SUMMARY", name)]
        if about:
            rows.append(_line("DESCRIPTION", about))
        if where:
            rows.append(_line("LOCATION", where))
        return [*rows, "TRANSP:TRANSPARENT", "END:VEVENT"]
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//NineS//Travel companion//EN", "CALSCALE:GREGORIAN"]
    out += event(trip.id, first, last, title, "\n".join(trip.notes), title)
    for d in days:
        if d.get("date"):
            day = date.fromisoformat(d["date"])
            about = "\n\n".join(_plain(f"{p['when']}: {p['text']}" if p["when"] else p["text"]) for p in d["parts"])
            out += event(f"{trip.id}-{day.isoformat()}", day, day, d.get("title") or f"{title}: {d['label']}", about, title)
    for b in trip.bookings:
        if b["date"]:
            out += _booked(f"{trip.id}-{b['id']}", stamp, b)
    return "\r\n".join([*out, "END:VCALENDAR", ""])
