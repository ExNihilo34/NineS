"""Searches worth remembering (4.7.0). The free map services take seconds and are often busy, and a trail has no signal. The last
answers stay in `data/finds.json`, on this PC only: they are on the screen at once while the services are asked again, and they
are all there is when nobody answers. Distances and opening hours are worked out anew each time.

Off until `enable(path)`. After KEEP_DAYS an answer is forgotten. Standard library only."""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from services import keeps, zones
from services.hours import now_at
from services.shapes import meters

logger = logging.getLogger("nines.finds")
MOST = 60
KEEP_DAYS = 30
SAME_SPOT = 500.0         # meters: a search made this close by is still an answer for here
_lock = threading.Lock()
_path: Optional[Path] = None


def enable(path: Path | str) -> None:
    global _path
    _path = Path(path)


def disable() -> None:
    global _path
    _path = None


def nearby_dict(p: Any, clock: Optional[datetime] = None) -> dict:
    said = now_at(p.hours, clock) if clock and p.hours else None
    return {"key": keeps.key(p.name, p.latitude, p.longitude), "name": p.name, "category": p.category, "miles": round(p.distance_miles, 2), "walk": p.walk_minutes,
            "address": "" if p.address == "Nearby" else p.address or "", "er": p.emergency_room, "rating": p.rating or 0, "ratings": p.user_ratings_total or 0,
            "open": p.open_now if p.open_now is not None or not said else said["open"], "price": p.price_level or "",
            "hours": said["text"] if said else p.hours or "", "lat": p.latitude,
            "lon": p.longitude, "maps": p.maps_url, "directions": p.directions_url,
            "wheelchair": p.wheelchair, "dogs": p.dogs_allowed}


def _norm(text: str) -> str:
    return " ".join((text or "").casefold().split())


def _load(path: Optional[Path] = None, now: Optional[float] = None) -> list[dict]:
    """The remembered answers, the newest first. A damaged file only means nothing is remembered."""
    path = path or _path
    try:
        rows = json.loads(path.read_text(encoding="utf-8")) if path else []
    except (OSError, ValueError):
        return []
    since = (now or time.time()) - KEEP_DAYS * 86400
    return [r for r in rows if isinstance(r, dict) and isinstance(r.get("places"), list) and isinstance(r.get("at"), (int, float)) and r["at"] >= since
            and isinstance(r.get("lat"), float) and isinstance(r.get("lon"), float)] if isinstance(rows, list) else []


def _save(rows: list[dict]) -> None:
    try:
        tmp = _path.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_path)
    except OSError as exc:
        logger.warning("A search could not be remembered (%s)", type(exc).__name__)


def _same(row: dict, what: str, place: str, open_now: bool, here: Optional[tuple[float, float]]) -> bool:
    if (_norm(row.get("asked", "")), _norm(row.get("place", "")), bool(row.get("open_now"))) != (_norm(what), _norm(place), open_now):
        return False
    return bool(place) or (here is not None and meters(here[0], here[1], row["lat"], row["lon"]) <= SAME_SPOT)


def remember(answer: dict, asked: str, place: str, open_now: bool, raw_hours: list[str], zone: str = "", now: Optional[float] = None) -> None:
    """Keep an answer that found something. `raw_hours`: the hours as the map writes them, one for each place; `zone`: the time zone there."""
    if _path is None or not answer["places"]:
        return
    row = {**{k: answer[k] for k in ("what", "where", "elsewhere")}, "lat": float(answer["lat"]), "lon": float(answer["lon"]), "asked": asked, "place": place,
           "open_now": open_now, "zone": zone, "at": now or time.time(), "places": [{**p, "raw_hours": h or ""} for p, h in zip(answer["places"], raw_hours)]}
    with _lock:
        rows = _load(now=now)
        # The second-best service knows no hours. Those a better one gave last time are kept.
        old = next((r for r in rows if _same(r, asked, place, open_now, (row["lat"], row["lon"]))), {"places": []})
        hours = {p.get("key"): p.get("raw_hours") for p in old["places"]}
        for p in row["places"]:
            p["raw_hours"] = p["raw_hours"] or hours.get(p.get("key")) or ""
        rest = [r for r in rows if not _same(r, asked, place, open_now, (row["lat"], row["lon"]))]
        _save([row, *rest][:MOST])


def recall(asked: str, place: str, open_now: bool, here: Optional[tuple[float, float]],
           path: Optional[Path] = None, now: Optional[float] = None, clock: Optional[datetime] = None) -> Optional[dict]:
    """The last answer to the same question from about the same spot, with distances from `here`; None when there is none.
    Without a time zone the hours are shown as the map writes them, and nobody claims that a place is open."""
    row = next((r for r in _load(path, now) if _same(r, asked, place, open_now, here)), None)
    if row is None:
        return None
    clock = clock or zones.clock(row.get("zone") or "")
    places = []
    for p in row["places"]:
        raw = p.get("raw_hours") or ""
        said = now_at(raw, clock) if clock and raw else None
        p = {k: v for k, v in p.items() if k != "raw_hours"} | {"open": said["open"] if said else None, "hours": said["text"] if said else raw}
        if here is not None and not row.get("elsewhere"):
            far = meters(here[0], here[1], p["lat"], p["lon"])
            p |= {"miles": round(far / 1609.344, 2), "walk": max(1, round(far / 75.0))}
        places.append(p)
    if open_now:
        places = [p for p in places if p["open"] is not False]
    if not row.get("elsewhere"):
        places.sort(key=lambda p: p["miles"])
    return {**{k: row[k] for k in ("what", "where", "lat", "lon", "elsewhere", "at")}, "places": places, "old": True}


def recent(path: Optional[Path] = None, most: int = 8) -> list[dict]:
    """What was looked for last, each question once."""
    out: dict[tuple, dict] = {}
    for r in _load(path):
        out.setdefault((_norm(r["asked"]), _norm(r["place"])), {"what": r["asked"], "place": r["place"], "where": r.get("where", ""), "at": r["at"], "count": len(r["places"])})
    return list(out.values())[:most]


def forget() -> None:
    with _lock:
        if _path is not None:
            _save([])
