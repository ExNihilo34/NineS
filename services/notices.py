"""What NineS said by itself (3.8.0): briefs, countdowns, digests, arrivals, warnings. The last ones are kept in
`data/notices.json`, so the desktop program can show them, also when Discord is closed or was never set up.

Off until `enable(path)` is called (run.py does that), so tests and dry runs never write a file."""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("nines.notices")

KEEP = 60
MAX_CHARS = 6000
JUST_STARTED = re.compile(r"^NineS v\S+ up$")          # said at every start: no news

_lock = threading.Lock()
_path: Optional[Path] = None


def enable(path: Path | str) -> None:
    global _path
    _path = Path(path)


def disable() -> None:
    global _path
    _path = None


def _load(path: Optional[Path] = None) -> dict[str, Any]:
    path = path or _path
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path else {}
        rows = [n for n in data.get("notices", []) if isinstance(n, dict) and n.get("text") and n.get("at")]
        return {"seen": float(data.get("seen") or 0), "notices": rows}
    except (OSError, ValueError, AttributeError, TypeError):
        return {"seen": 0.0, "notices": []}


def _save(data: dict[str, Any]) -> None:
    try:
        tmp = _path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_path)
    except OSError as exc:
        logger.warning("Notices could not be saved (%s)", type(exc).__name__)


def add(text: str, now: Optional[float] = None) -> None:
    """Remember one message. Never raises: posting it matters more than keeping it."""
    text = (text or "").strip()
    if _path is None or not text or JUST_STARTED.match(text):
        return
    with _lock:
        data = _load()
        rows = data["notices"]
        if rows and rows[-1]["text"] == text[:MAX_CHARS]:
            return
        at = max(now or time.time(), rows[-1]["at"] + 0.001 if rows else 0)
        data["notices"] = (rows + [{"at": at, "text": text[:MAX_CHARS]}])[-KEEP:]
        _save(data)


def split(text: str) -> tuple[str, str]:
    """(title, the rest) of a message: its first line without marks and pictures."""
    first, _, rest = text.partition("\n")
    title = re.sub(r"<[^>]*>|[*_`#>]", "", first)
    title = re.sub(r"^[^\w\"“(]+", "", title).strip(" :·-—")
    if len(title) > 90:
        return title[:88].rsplit(" ", 1)[0] + "…", text
    return title or "From NineS", rest.strip()


def latest(path: Optional[Path] = None) -> list[dict[str, Any]]:
    """Newest first: {"at", "title", "text", "new"}. `path` is for reading while NineS is off."""
    data = _load(path)
    out = []
    for row in reversed(data["notices"]):
        title, rest = split(row["text"])
        out.append({"at": row["at"], "title": title, "text": rest, "new": row["at"] > data["seen"]})
    return out


def unread() -> dict[str, Any]:
    """{"count", "title", "at"}: how many are new, and the newest of them."""
    new = [n for n in latest() if n["new"]]
    return {"count": len(new), "title": new[0]["title"] if new else "", "at": new[0]["at"] if new else 0}


def mark_seen(until: float) -> None:
    """Everything up to that moment has been looked at. What arrives later stays new."""
    with _lock:
        data = _load()
        if _path is not None and until > data["seen"]:
            data["seen"] = until
            _save(data)
