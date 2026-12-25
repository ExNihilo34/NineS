"""Places the traveler keeps (4.2.0): found in a search, meant for later. `data/keeps.json`, on this PC only.

They come back where they help: on the map, when NineS answers a question close to one, and in the plan of a trip there.
Off until `enable(path)` is called (run.py does that), so tests and dry runs never write a file. Never used in #break_room."""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any, Optional

from services.shapes import meters

logger = logging.getLogger("nines.keeps")

MOST = 500
TRASH = 20
TRIP_MILES = 40.0                 # a kept place this close to a trip's destination belongs to that trip
TEXT = {"name": 160, "category": 80, "address": 240, "price": 20, "maps": 600, "directions": 600}

_lock = threading.Lock()
_path: Optional[Path] = None


class KeepError(RuntimeError):
    """Said to the traveler as it is."""


def enable(path: Path | str) -> None:
    global _path
    _path = Path(path)


def disable() -> None:
    global _path
    _path = None


def key(name: str, lat: float, lon: float) -> str:
    """The same place found twice has the same key: its name and its spot to about 100 meters."""
    return hashlib.sha1(f"{' '.join(name.lower().split())}|{lat:.3f}|{lon:.3f}".encode()).hexdigest()[:12]


def _load(path: Optional[Path] = None) -> dict[str, list[dict]]:
    path = path or _path
    if path is None or not path.exists():
        return {"places": [], "trash": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("not a list of places")
    return {part: [p for p in data.get(part) or [] if isinstance(p, dict) and p.get("id") and p.get("name")]
            for part in ("places", "trash")}


def _open() -> dict[str, list[dict]]:
    """For a change: a file that cannot be read is never written over."""
    if _path is None:
        raise KeepError("Places can't be kept right now.")
    try:
        return _load()
    except (OSError, ValueError) as exc:
        logger.warning("Kept places could not be read (%s)", type(exc).__name__)
        raise KeepError("The file with your kept places can't be read, so nothing was changed.") from None


def _save(data: dict[str, list[dict]]) -> None:
    try:
        tmp = _path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_path)
    except OSError as exc:
        logger.warning("Kept places could not be saved (%s)", type(exc).__name__)
        raise KeepError("That couldn't be saved. Try again in a moment.") from None


def latest(path: Optional[Path] = None) -> list[dict]:
    """All kept places, the newest first; [] when there is nothing to read."""
    try:
        return _load(path)["places"][::-1]
    except (OSError, ValueError) as exc:
        logger.warning("Kept places could not be read (%s)", type(exc).__name__)
        return []


def keep(place: dict[str, Any], now: Optional[float] = None) -> dict:
    """Keep a place. One that is kept already stays as it is; one that was taken off comes back with its note."""
    name = " ".join(str(place.get("name") or "").split())
    try:
        lat, lon = float(place["lat"]), float(place["lon"])
    except (KeyError, TypeError, ValueError):
        lat = lon = 0.0
    if not name or not (lat or lon) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise KeepError("That place has no spot on the map, so it can't be kept.")
    row = {part: " ".join(str(place.get(part) or "").split())[:most] for part, most in TEXT.items()}
    for part in ("maps", "directions"):
        if not row[part].startswith("https://"):
            row[part] = ""
    try:
        rating = round(float(place.get("rating") or 0), 1)
    except (TypeError, ValueError):
        rating = 0
    row.update(id=key(name, lat, lon), lat=lat, lon=lon, rating=rating, note="", been=False, at=now or time.time())
    with _lock:
        data = _open()
        for old in data["places"]:
            if old["id"] == row["id"]:
                return old
        if len(data["places"]) >= MOST:
            raise KeepError(f"{MOST} places are kept already. Take some off the list first.")
        row = next((p for p in data["trash"] if p["id"] == row["id"]), row)
        data["places"].append(row)
        data["trash"] = [p for p in data["trash"] if p["id"] != row["id"]]
        _save(data)
    return row


def change(which: str, note: Optional[str] = None, been: Optional[bool] = None) -> dict:
    with _lock:
        data = _open()
        for row in data["places"]:
            if row["id"] == which:
                if note is not None:
                    row["note"] = " ".join(note.split())[:300]
                if been is not None:
                    row["been"] = bool(been)
                _save(data)
                return row
    raise KeepError("That place isn't on your list any more.")


def drop(which: str) -> dict:
    with _lock:
        data = _open()
        row = next((p for p in data["places"] if p["id"] == which), None)
        if row is None:
            raise KeepError("That place isn't on your list any more.")
        data["places"].remove(row)
        data["trash"] = (data["trash"] + [row])[-TRASH:]
        _save(data)
    return row


def restore() -> dict:
    """Bring back the place taken off last."""
    with _lock:
        data = _open()
        if not data["trash"]:
            raise KeepError("There is nothing to bring back.")
        row = data["trash"].pop()
        data["places"].append(row)
        _save(data)
    return row


def near(lat: float, lon: float, miles: float, path: Optional[Path] = None) -> list[dict]:
    """Kept places around a spot, the closest first, each with "miles"."""
    rows = [{**p, "miles": round(meters(lat, lon, p["lat"], p["lon"]) / 1609.344, 2)} for p in latest(path)]
    return sorted((p for p in rows if p["miles"] <= miles), key=lambda p: p["miles"])


def grouped(here: Optional[tuple[float, float]], trips: list[tuple[str, float, float]], path: Optional[Path] = None) -> list[dict]:
    """The whole list as it is read: close by, then what belongs to a coming trip, then the rest; places already been to
    come last. Every row gets "group" and "miles" (None while nobody knows where the phone is)."""
    out = []
    for p in latest(path):
        miles = round(meters(*here, p["lat"], p["lon"]) / 1609.344, 2) if here else None
        trip = next((n for n, (_, a, o) in enumerate(trips) if meters(a, o, p["lat"], p["lon"]) / 1609.344 <= TRIP_MILES), None)
        if p.get("been"):
            rank, group = 9999, "Been there"
        elif miles is not None and miles <= 2:
            rank, group = 0, "Close by"
        elif trip is not None:
            rank, group = 10 + trip, f"For {trips[trip][0]}"
        elif miles is not None and miles <= 60:
            rank, group = 5, "Around here"
        else:
            rank, group = 5000, "Farther away" if here else "Everywhere"
        out.append(((rank, miles or 0), {**p, "group": group, "miles": miles}))
    return [row for _, row in sorted(out, key=lambda x: x[0])]


def for_prompt(lat: float, lon: float, miles: float = 1.5, most: int = 6) -> str:
    """What NineS is told when it answers near a kept place; "" when there is none."""
    rows = [p for p in near(lat, lon, miles) if not p.get("been")][:most]
    if not rows:
        return ""
    lines = [f"- {p['name']}" + (f" ({p['category']})" if p.get("category") else "") + f", {p['miles']} mi"
             + (f". Their note: {p['note']}" if p.get("note") else "") for p in rows]
    return ("=== PLACES THE TRAVELER KEPT FOR LATER, CLOSE TO HERE ===\nMention one only if it fits the question. "
            "Whether it is open now is not known.\n" + "\n".join(lines))
