"""Places an answer names (4.8.0). When NineS answers with places it looked up on the map, the window shows them under the answer and as pins.
Only places from that lookup count, and only those the answer really names: nothing is guessed from the words alone.

`data/mentions.json`, on this PC only: the last 80 answers with places, found again by the answer's own words. Off until `enable(path)`."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from pathlib import Path
from typing import Optional

from services import zones
from services.hours import now_at

logger = logging.getLogger("nines.mentions")
MOST = 80
EACH = 12
_lock = threading.Lock()
_path: Optional[Path] = None


def enable(path: Path | str) -> None:
    global _path
    _path = Path(path)


def disable() -> None:
    global _path
    _path = None


def _key(answer: str) -> str:
    return hashlib.sha1(" ".join((answer or "").split())[:400].encode("utf-8")).hexdigest()[:16]


def named(answer: str, places: list[dict]) -> list[dict]:
    """The places the answer names, in the order it names them: by its link to the place, else by the whole name."""
    out = []
    for p in places:
        at = answer.find(p["maps"]) if p.get("maps") else -1
        if at < 0 and len(p["name"]) >= 3:
            hit = re.search(rf"(?<!\w){re.escape(p['name'])}(?!\w)", answer, re.I)
            at = hit.start() if hit else -1
        if at >= 0 and (p["lat"] or p["lon"]):
            out.append((at, p))
    return [p for _, p in sorted(out, key=lambda x: x[0])][:EACH]


def _load(path: Optional[Path]) -> dict[str, list[dict]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path else {}
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, list)} if isinstance(data, dict) else {}


def remember(answer: str, places: list[dict], zone: str = "") -> None:
    """`zone`: the time zone there, so that "open until 7 PM" is worked out when the answer is read, not when it was written."""
    found = [{**p, "zone": zone} for p in named(answer, places)]
    if _path is None or not found:
        return
    with _lock:
        rows = _load(_path)
        rows.pop(_key(answer), None)
        rows[_key(answer)] = found
        _write(dict(list(rows.items())[-MOST:]))


def _write(rows: dict) -> None:
    try:
        tmp = _path.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_path)
    except OSError as exc:
        logger.warning("The places of an answer could not be saved (%s)", type(exc).__name__)


def book(path: Optional[Path] = None) -> dict[str, list[dict]]:
    """All of them, read once for a whole conversation."""
    return _load(path or _path)


def of(answer: str, rows: Optional[dict] = None) -> list[dict]:
    out = []
    for p in (book() if rows is None else rows).get(_key(answer), []):
        now = zones.clock(p.get("zone") or "")
        said = now_at(p["hours"], now) if now and p.get("hours") else None
        out.append({**p, "open": said["open"], "hours": said["text"]} if said else p)
    return out


def forget() -> None:
    """With the conversation goes what it named."""
    with _lock:
        if _path is not None and _path.exists():
            _write({})
