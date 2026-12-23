"""What the desktop can still show while NineS is not running: the saved places, map, journal, chat and trips,
read from the database without ever writing to it. Standard library only."""
from __future__ import annotations

import json
import sqlite3
import time
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

from services.shapes import entry_dict, known, place_label, stop_dict, thin_trail, trail_miles, visited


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


def _trip(raw: dict, focus: str) -> dict:
    start, end = raw.get("start") or "", raw.get("end") or ""
    today = date.today().isoformat()
    status = "undated" if not start else "upcoming" if start > today else "past" if (end and end < today) else "now"
    title = ", ".join(x for x in (known(raw.get("city")), known(raw.get("country"))) if x) or str(raw.get("destination"))
    return {"id": raw.get("id") or "", "title": title, "city": known(raw.get("city")),
            "country": known(raw.get("country")), "destination": raw.get("destination") or "",
            "lat": raw.get("lat") or 0.0, "lon": raw.get("lon") or 0.0, "start": start, "end": end,
            "dates": f"{start} – {end}" if start and end else start or "dates not set", "countdown": "",
            "status": status, "days_until": None, "focus": raw.get("id") == focus,
            "interests": raw.get("interests") or "", "notes": raw.get("notes") or [],
            "planned": bool(raw.get("itinerary")), "can_undo": False}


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
    if name not in ("overview", "map", "journal", "conversation", "trips", "trip") or not db.is_file():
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
    if name == "conversation":
        turns = _rows(db, "SELECT role, content, created_at FROM conversation_turns WHERE user_id=? "
                          "ORDER BY id DESC LIMIT 60", (uid,))
        return {"turns": [{"role": t.role, "text": t.content, "at": t.created_at} for t in turns[::-1]], "summary": ""}
    if name == "trips":
        return {"trips": [row for row, _ in _trips(data_dir, uid)]}
    if name == "trip":
        for row, raw in _trips(data_dir, uid):
            if row["id"] == params.get("id"):
                text = raw.get("itinerary") or ""
                return {**row, "days": [], "itinerary": text, "places": [], "money": {}, "forecast": None}
        return None
    since = _days(params, 90 if name != "map" else 30)
    if name == "overview":
        since = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
    stops = _rows(db, "SELECT * FROM trip_stops WHERE user_id=? AND last_seen_at>=? ORDER BY arrived_at", (uid, since))
    if name == "journal":
        rows = _rows(db, "SELECT * FROM travel_journal WHERE user_id=? AND created_at>=? ORDER BY created_at DESC "
                         "LIMIT 500", (uid, since))
        return {"entries": [entry_dict(e) for e in rows], "stops": [stop_dict(s) for s in stops][::-1], "days": 90}
    points = [vars(p) for p in _rows(db, "SELECT latitude, longitude, recorded_at FROM location_history "
                                         "WHERE user_id=? AND recorded_at>=? ORDER BY recorded_at", (uid, since))]
    lines = thin_trail(points)
    if name == "map":
        return {"days": params.get("days") or 30, "lines": lines, "stops": [stop_dict(s) for s in stops],
                "points": len(points), "miles": trail_miles(lines), "cities": visited(stops),
                "here": [me.latitude, me.longitude] if fix else None,
                "hotel": [me.hotel_lat, me.hotel_lon] if me.hotel_lat else None}
    last = _rows(db, "SELECT * FROM travel_journal WHERE user_id=? ORDER BY created_at DESC LIMIT 1", (uid,))
    focus = next((row for row, _ in _trips(data_dir, uid) if row["focus"]), None)
    try:
        briefing = json.loads((data_dir / "desk_briefing.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        briefing = None
    return {"version": "", "owner": "", "weather": {}, "money": {}, "proactive": bool(me.proactive_enabled),
            "hotel": {"name": me.hotel_name, "address": me.hotel_address or "", "lat": me.hotel_lat,
                      "lon": me.hotel_lon} if me.hotel_name else None,
            "place": {"name": place_label(me.neighborhood, me.city, me.country), "neighborhood": known(me.neighborhood),
                      "city": known(me.city), "country": known(me.country), "code": me.country_code or "",
                      "address": me.formatted_address or "", "lat": me.latitude, "lon": me.longitude,
                      "accuracy": me.accuracy_m, "updated": me.updated_at, "since": me.dwell_started_at} if fix else None,
            "check": {"title": "NineS is not running", "level": "problem", "lines": []},
            "stops": [stop_dict(s) for s in stops], "miles_today": trail_miles(lines), "pings_today": len(points),
            "journal": entry_dict(last[0]) if last else None, "trip": focus, "briefing": briefing}
