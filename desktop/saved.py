"""What the desktop can still show while NineS is not running: the saved places, map, journal, chat and trips,
read from the database without ever writing to it. Standard library only."""
from __future__ import annotations

import base64
import json
import re
import sqlite3
import time
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

from services import finds, keeps, mentions, notices, phrases, recall
from services import bookings, checklist, spending, today, zones
from services.emergency import emergency
from services.shapes import day_span, entry_dict, known, lookback, place_label, plan_parts, stop_dict, thin_trail, trail_miles, turn_dict, visited, without_jumps, sun_times

_DAY = re.compile(r"^\s*(?:#{1,4}\s*)?\*{0,2}\s*((?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,?\s+[A-Z][a-z]{2,8}\s+\d{1,2}|Day\s+\d{1,2})\b")


def _rows(db: Path, sql: str, args: tuple = ()) -> list[SimpleNamespace]:
    con = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True, timeout=3)
    try:
        con.row_factory = sqlite3.Row
        return [SimpleNamespace(**dict(r)) for r in con.execute(sql, args)]
    finally:
        con.close()


def _days(params: dict, default: int) -> float:
    try:
        days = max(1, min(3650, int(params.get("days") or default)))
    except (TypeError, ValueError):
        days = default
    return time.time() - days * 86400


def _when(start: str, end: str, status: str) -> tuple[str, str]:
    """The same words the engine uses: "Thu Jan 14 – Sun Jan 17, 2027" and "in 22 days"."""
    try:
        s, e = date.fromisoformat(start), date.fromisoformat(end or start)
    except ValueError:
        return "dates not set", "dates not set"
    label = f"{s:%a %b} {s.day} – {e:%a %b} {e.day}, {e.year}" if end else f"from {s:%a %b} {s.day}, {s.year}"
    today = date.today()
    if status == "upcoming":
        left = (s - today).days
        return label, "tomorrow" if left == 1 else f"in {left} days"
    if status == "now":
        return label, "starts today" if s == today else f"day {(today - s).days + 1} of {(e - s).days + 1}" if end else "under way"
    ago = (today - e).days
    return label, "ended yesterday" if ago == 1 else f"ended {ago} days ago"


def _trip(raw: dict, focus: str) -> dict:
    start, end = raw.get("start") or "", raw.get("end") or ""
    today = date.today().isoformat()
    status = "undated" if not start else "upcoming" if start > today else "past" if (end and end < today) else "now"
    title = ", ".join(x for x in (known(raw.get("city")), known(raw.get("country"))) if x) or str(raw.get("destination"))
    return {"id": raw.get("id") or "", "title": title, "city": known(raw.get("city")),
            "country": known(raw.get("country")), "destination": raw.get("destination") or "",
            "lat": raw.get("lat") or 0.0, "lon": raw.get("lon") or 0.0, "start": start, "end": end,
            "dates": _when(start, end, status)[0], "countdown": _when(start, end, status)[1],
            "status": status, "days_until": None, "focus": raw.get("id") == focus,
            "interests": raw.get("interests") or "", "notes": raw.get("notes") or [],
            "planned": bool(raw.get("itinerary")), "can_undo": False,
            "bookings": bookings.shown(bookings.clean(raw.get("bookings"))),
            "todo": checklist.clean(raw.get("todo")), "ready": checklist.ready(checklist.clean(raw.get("todo")))}


def _spent(raw: dict, row: dict) -> dict:
    ends = [date.fromisoformat(x) if x else None for x in (row["start"], row["end"])]
    return spending.shown(spending.clean(raw.get("spent")), spending.number(raw.get("budget")) or 0.0, *ends, date.today())


def _date_of(label: str, start: str) -> str:
    """The date behind "Thu Jan 14" or "Day 2" in a trip that starts on `start`; "" when the two don't fit."""
    if not start:
        return ""
    first = date.fromisoformat(start)
    if label.lower().startswith("day"):
        return (first + timedelta(days=int(label.split()[-1]) - 1)).isoformat()
    month, number = label.replace(",", " ").split()[-2:]
    return next((d.isoformat() for d in (first + timedelta(days=n) for n in range(120)) if d.day == int(number) and f"{d:%b}" == month[:3]), "")


def _plan_days(text: str, start: str = "") -> list[dict]:
    """The saved plan cut at its day headings ("## Thu Jan 14: ..."), for reading it without the engine."""
    days: list[list[str]] = []
    for line in text.splitlines():
        if m := _DAY.match(line):
            days.append([m.group(1), line])
        elif days and line.startswith("#") and not line.startswith("####"):
            days.append(["", line])
        elif days:
            days[-1].append(line)
    return [{"date": _date_of(label, start), "label": label, "text": "\n".join(rest).strip(), **plan_parts("\n".join(rest))}
            for label, *rest in days if label]


def _trips(data_dir: Path, uid: int) -> list[tuple[dict, dict]]:
    try:
        store = json.loads((data_dir / "trips.json").read_text(encoding="utf-8"))
        focus = (store.get("selected") or {}).get(str(uid), "")
        return [(_trip(t, focus), t) for t in (store.get("trips") or {}).get(str(uid), []) if isinstance(t, dict)]
    except (OSError, ValueError, AttributeError):
        return []


def answer(data_dir: Path, name: str, params: dict) -> Optional[dict]:
    """The saved version of an answer, or None when it needs a running NineS."""
    db = Path(data_dir) / "nines_companion.db"
    if name == "notices":
        return {"notices": notices.latest(data_dir / "notices.json")}
    if name == "keeps":
        return {"ok": True, "saved": True, "data": {"places": keeps.grouped(None, [], data_dir / "keeps.json")}}
    if name == "phrases":
        rows = phrases.book(data_dir)
        places = {p["code"]: {"country": p["country"], "code": p["code"], "why": "in your book"} for p in rows}
        return {"ok": True, "saved": True, "data": {"places": list(places.values()), "phrases": rows, "essentials": len(phrases.ESSENTIALS)}}
    if name == "phrase_sound":
        mp3 = phrases.sound(str(params.get("id") or ""), data_dir)
        return {"ok": True, "saved": True, "data": {"audio": base64.b64encode(mp3).decode("ascii")}} if mp3 else None
    if name not in ("overview", "map", "journal", "conversation", "trips", "trip", "lookback", "day_trail", "nearby", "nearby_last", "finds", "recall") or not db.is_file():
        return None
    try:
        data = _answer(Path(data_dir), db, name, params)
    except (sqlite3.Error, OSError, AttributeError, TypeError, ValueError):
        return None
    return None if data is None else {"ok": True, "saved": True, "data": data}


def _answer(data_dir: Path, db: Path, name: str, params: dict) -> Any:
    states = _rows(db, "SELECT * FROM user_state ORDER BY updated_at DESC LIMIT 1")
    if not states:
        return None
    me = states[0]
    uid = me.user_id
    fix = bool(me.latitude or me.longitude)
    if name == "recall":
        journal, talk = _answer(data_dir, db, "journal", {"days": 3650}), _answer(data_dir, db, "conversation", {})
        going = [{**row, "days": _plan_days(raw.get("itinerary") or "", row["start"]), "costs": spending.clean(raw.get("spent"))} for row, raw in _trips(data_dir, uid)]
        return {"hits": recall.search(str(params.get("q") or ""), {**journal, **talk, "kept": keeps.grouped(None, [], data_dir / "keeps.json"), "trips": going, "phrases": phrases.book(data_dir)})}
    if name == "finds":
        return {"recent": finds.recent(data_dir / "finds.json")}
    if name in ("nearby", "nearby_last"):
        here = (me.latitude, me.longitude) if fix else None
        return finds.recall(str(params.get("what") or ""), str(params.get("place") or ""), bool(params.get("open_now")), here, data_dir / "finds.json")
    if name == "conversation":
        turns = _rows(db, "SELECT role, content, created_at FROM conversation_turns WHERE user_id=? "
                          "ORDER BY id DESC LIMIT 60", (uid,))
        named = mentions.book(data_dir / "mentions.json")
        return {"turns": [{**turn_dict(t.role, t.content, t.created_at), "places": mentions.of(t.content, named) if t.role != "user" else []} for t in turns[::-1]], "summary": ""}
    if name == "trips":
        return {"trips": [row for row, _ in _trips(data_dir, uid)]}
    if name == "trip":
        for row, raw in _trips(data_dir, uid):
            if row["id"] == params.get("id"):
                text = raw.get("itinerary") or ""
                return {**row, "days": _plan_days(text, row["start"]), "itinerary": text, "places": [],
                        "kept": keeps.near(row["lat"], row["lon"], keeps.TRIP_MILES, data_dir / "keeps.json") if row["lat"] or row["lon"] else [],
                        "money": {}, "forecast": None, "spent": _spent(raw, row)}
        return None
    if name == "day_trail":
        start, end = day_span(str(params.get("date")), str(params.get("zone") or ""))
        lines = thin_trail(without_jumps([vars(p) for p in _rows(db, "SELECT latitude, longitude, recorded_at FROM location_history WHERE user_id=? "
                                                                     "AND recorded_at>=? AND recorded_at<? ORDER BY recorded_at", (uid, start, end))]))
        return {"lines": lines, "miles": trail_miles(lines)}
    since = _days(params, 90 if name != "map" else 30)
    if name == "overview":
        since = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
    stops = _rows(db, "SELECT * FROM trip_stops WHERE user_id=? AND last_seen_at>=? ORDER BY arrived_at", (uid, since))
    zoned = zones.read(data_dir / "zones.json")
    if name == "journal":
        rows = _rows(db, "SELECT * FROM travel_journal WHERE user_id=? AND created_at>=? ORDER BY created_at DESC "
                         "LIMIT 500", (uid, since))
        return {"entries": zones.mark([entry_dict(e) for e in rows], zoned), "stops": zones.mark([stop_dict(s) for s in stops][::-1], zoned), "days": 90}
    points = [vars(p) for p in _rows(db, "SELECT latitude, longitude, recorded_at FROM location_history "
                                         "WHERE user_id=? AND recorded_at>=? ORDER BY recorded_at", (uid, since))]
    if name == "lookback":
        written = _rows(db, "SELECT COUNT(*) AS n FROM travel_journal WHERE user_id=? AND created_at>=?", (uid, since))
        return lookback(points, stops, written[0].n, int(params.get("days") or 90), time.time())
    lines = thin_trail(without_jumps(points))
    if name == "map":
        return {"days": params.get("days") or 30, "lines": lines, "stops": zones.mark([stop_dict(s) for s in stops], zoned),
                "points": len(points), "miles": trail_miles(lines), "cities": visited(stops),
                "here": [me.latitude, me.longitude] if fix else None,
                "hotel": [me.hotel_lat, me.hotel_lon] if me.hotel_lat else None}
    day = today.local_date(zoned.get(zones.spot({"lat": me.latitude, "lon": me.longitude}), "") if fix else "")
    plan = None
    for row, raw in sorted(_trips(data_dir, uid), key=lambda t: not t[0]["focus"]):
        if row["start"] and row["start"] <= day.isoformat() <= (row["end"] or day.isoformat()):
            plan = today.plan_of(day, _plan_days(raw.get("itinerary") or "", row["start"]), raw.get("been"), stops, row["bookings"])
        if plan:
            money = _spent(raw, row) if raw.get("spent") or raw.get("budget") else None
            plan = {**plan, "id": row["id"], "trip": row["title"], "spent": money and {k: money[k] for k in ("today", "each", "total", "budget")}}
            break
    last = _rows(db, "SELECT * FROM travel_journal WHERE user_id=? ORDER BY created_at DESC LIMIT 1", (uid,))
    focus = next((row for row, _ in _trips(data_dir, uid) if row["focus"]), None)
    try:
        briefing = json.loads((data_dir / "desk_briefing.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        briefing = None
    return {"version": "", "owner": "", "weather": {}, "money": {"emergency_number": emergency(me.country_code)}, "proactive": bool(me.proactive_enabled),
            "hotel": {"name": me.hotel_name, "address": me.hotel_address or "", "lat": me.hotel_lat,
                      "lon": me.hotel_lon} if me.hotel_name else None,
            "place": {"name": place_label(me.neighborhood, me.city, me.country), "neighborhood": known(me.neighborhood),
                      "city": known(me.city), "country": known(me.country), "code": me.country_code or "",
                      "address": me.formatted_address or "", "lat": me.latitude, "lon": me.longitude,
                      "accuracy": me.accuracy_m, "updated": me.updated_at, "since": me.dwell_started_at,
                      "sun": sun_times(me.latitude, me.longitude, time.time())} if fix else None,
            "check": {"title": "NineS is not running", "level": "problem", "lines": []},
            "stops": [stop_dict(s) for s in stops], "miles_today": trail_miles(lines), "pings_today": len(points),
            "journal": zones.mark([entry_dict(last[0])], zoned)[0] if last else None, "trip": focus, "today": plan, "briefing": briefing,
            "news": {"count": sum(n["new"] for n in notices.latest(data_dir / "notices.json")), "title": "", "at": 0}}
